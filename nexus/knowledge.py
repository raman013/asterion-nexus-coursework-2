"""Knowledge resource, versioning and approval workflow REST endpoints."""
from flask import Blueprint, jsonify, request, g
from .db import get_db, audit
from .security import login_required, roles_required

knowledge_bp = Blueprint("knowledge", __name__, url_prefix="/api")


def can_view_resource(resource):
    if resource["access_level"] != "restricted":
        return True
    return g.user["role"] in ("admin", "steward") or resource["created_by"] == g.user["id"]


def resource_payload(row):
    return {key: row[key] for key in row.keys()}


def get_resource(resource_id):
    return get_db().execute(
        """SELECT r.*, u.full_name AS creator_name,
           (SELECT rv.id FROM resource_versions rv WHERE rv.resource_id=r.id AND rv.version_number=r.current_version) AS current_version_id,
           (SELECT rv.status FROM resource_versions rv WHERE rv.resource_id=r.id AND rv.version_number=r.current_version) AS version_status
           FROM resources r JOIN users u ON u.id=r.created_by WHERE r.id=?""",
        (resource_id,),
    ).fetchone()


@knowledge_bp.get("/resources")
@login_required
def list_resources():
    query = (request.args.get("q") or "").strip()
    status = (request.args.get("status") or "").strip()
    sql = """SELECT r.*,u.full_name AS creator_name,
             (SELECT COUNT(*) FROM approvals a JOIN resource_versions rv ON rv.id=a.resource_version_id WHERE rv.resource_id=r.id AND rv.version_number=r.current_version AND a.decision='approved') AS approval_count
             FROM resources r JOIN users u ON u.id=r.created_by WHERE 1=1"""
    params = []
    if query:
        sql += " AND (r.title LIKE ? OR r.description LIKE ? OR r.category LIKE ?)"
        params.extend([f"%{query}%"] * 3)
    if status:
        sql += " AND r.status=?"
        params.append(status)
    sql += " ORDER BY r.updated_at DESC, r.id DESC"
    rows = get_db().execute(sql, params).fetchall()
    visible = [resource_payload(row) for row in rows if can_view_resource(row)]
    return jsonify({"resources": visible})


@knowledge_bp.post("/resources")
@roles_required("admin", "author", "steward", "engineer", "partner_engineer")
def create_resource():
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    content = (data.get("content") or "").strip()
    if not title or not content:
        return jsonify({"error": "Resource title and initial content are required."}), 400
    access_level = data.get("access_level", "internal")
    if access_level not in ("internal", "project", "restricted"):
        return jsonify({"error": "Invalid access level."}), 400
    owner_org = (data.get("owner_org") or g.user["organisation"]).strip()
    db = get_db()
    try:
        cursor = db.execute(
            "INSERT INTO resources (title,description,category,owner_org,access_level,project_name,created_by) VALUES (?,?,?,?,?,?,?)",
            (title, (data.get("description") or "").strip(), (data.get("category") or "Procedure").strip(), owner_org, access_level, (data.get("project_name") or "").strip() or None, g.user["id"]),
        )
        resource_id = cursor.lastrowid
        db.execute(
            "INSERT INTO resource_versions (resource_id,version_number,content,change_summary,created_by) VALUES (?,?,?,?,?)",
            (resource_id, 1, content, "Initial version", g.user["id"]),
        )
        db.execute(
            "INSERT INTO resource_contributions (resource_id,organisation,contribution_description,permission_to_reuse) VALUES (?,?,?,?)",
            (resource_id, owner_org, "Initial resource ownership", 1 if data.get("permission_to_reuse", True) else 0),
        )
        db.commit()
    except Exception:
        db.rollback()
        return jsonify({"error": "The resource could not be saved."}), 400
    audit("RESOURCE_CREATED", "resource", resource_id, f"Created resource: {title}", g.user["id"])
    return jsonify({"id": resource_id, "message": "Resource created as a draft."}), 201


@knowledge_bp.get("/resources/<int:resource_id>")
@login_required
def resource_detail(resource_id):
    resource = get_resource(resource_id)
    if resource is None:
        return jsonify({"error": "Resource not found."}), 404
    if not can_view_resource(resource):
        return jsonify({"error": "You do not have permission to view this resource."}), 403
    db = get_db()
    versions = db.execute(
        """SELECT rv.*,u.full_name AS author_name,
           (SELECT COUNT(*) FROM approvals a WHERE a.resource_version_id=rv.id AND a.decision='approved') AS approvals,
           (SELECT COUNT(*) FROM approvals a WHERE a.resource_version_id=rv.id AND a.decision='rejected') AS rejections
           FROM resource_versions rv JOIN users u ON u.id=rv.created_by
           WHERE rv.resource_id=? ORDER BY rv.version_number DESC""", (resource_id,)
    ).fetchall()
    contributions = db.execute("SELECT * FROM resource_contributions WHERE resource_id=? ORDER BY id", (resource_id,)).fetchall()
    current = next((dict(v) for v in versions if v["version_number"] == resource["current_version"]), None)
    approval_rows = []
    if current:
        approval_rows = [dict(row) for row in db.execute(
            "SELECT a.*,u.full_name AS reviewer_name FROM approvals a JOIN users u ON u.id=a.reviewer_id WHERE a.resource_version_id=? ORDER BY a.decided_at",
            (current["id"],),
        ).fetchall()]
    return jsonify({"resource": dict(resource), "current_version": current, "versions": [dict(v) for v in versions], "contributions": [dict(c) for c in contributions], "approvals": approval_rows, "required_approvals": current_app_required_approvals()})


def current_app_required_approvals():
    from flask import current_app
    return current_app.config["REQUIRED_RESOURCE_APPROVALS"]


@knowledge_bp.post("/resources/<int:resource_id>/versions")
@roles_required("admin", "author", "steward", "engineer", "partner_engineer")
def add_version(resource_id):
    data = request.get_json(silent=True) or {}
    content = (data.get("content") or "").strip()
    if not content:
        return jsonify({"error": "Version content is required."}), 400
    db = get_db()
    resource = db.execute("SELECT * FROM resources WHERE id=?", (resource_id,)).fetchone()
    if resource is None:
        return jsonify({"error": "Resource not found."}), 404
    if resource["status"] == "in_review":
        return jsonify({"error": "A new version cannot be created while the current version is under review."}), 409
    if resource["status"] == "withdrawn":
        return jsonify({"error": "A withdrawn resource cannot be revised. Create a new resource instead."}), 409
    if resource["created_by"] != g.user["id"] and g.user["role"] not in ("admin", "steward"):
        return jsonify({"error": "Only the resource author or a steward can create a new version."}), 403
    version_number = resource["current_version"] + 1
    cursor = db.execute(
        "INSERT INTO resource_versions (resource_id,version_number,content,change_summary,created_by) VALUES (?,?,?,?,?)",
        (resource_id, version_number, content, (data.get("change_summary") or "Updated resource").strip(), g.user["id"]),
    )
    db.execute("UPDATE resources SET current_version=?,status='draft',updated_at=CURRENT_TIMESTAMP WHERE id=?", (version_number, resource_id))
    db.commit()
    audit("RESOURCE_VERSION_CREATED", "resource", resource_id, f"Created version {version_number}", g.user["id"])
    return jsonify({"version_id": cursor.lastrowid, "version_number": version_number, "message": "New draft version created."}), 201


@knowledge_bp.post("/resources/<int:resource_id>/submit")
@roles_required("admin", "author", "steward", "engineer", "partner_engineer")
def submit_resource(resource_id):
    db = get_db()
    resource = db.execute("SELECT * FROM resources WHERE id=?", (resource_id,)).fetchone()
    if resource is None:
        return jsonify({"error": "Resource not found."}), 404
    if resource["created_by"] != g.user["id"] and g.user["role"] not in ("admin", "steward"):
        return jsonify({"error": "Only the author or a steward can submit this resource."}), 403
    if resource["status"] != "draft":
        return jsonify({"error": "Only a draft version can be submitted. Create a new version before resubmitting a rejected resource."}), 409
    restricted_contribution = db.execute("SELECT organisation FROM resource_contributions WHERE resource_id=? AND permission_to_reuse=0 LIMIT 1", (resource_id,)).fetchone()
    if restricted_contribution and resource["access_level"] != "restricted":
        return jsonify({"error": f"Contribution from {restricted_contribution['organisation']} has no reuse permission. Set access to restricted before submitting or obtain permission."}), 409
    version = db.execute("SELECT id FROM resource_versions WHERE resource_id=? AND version_number=?", (resource_id, resource["current_version"])).fetchone()
    db.execute("UPDATE resource_versions SET status='in_review' WHERE id=?", (version["id"],))
    db.execute("UPDATE resources SET status='in_review',updated_at=CURRENT_TIMESTAMP WHERE id=?", (resource_id,))
    db.commit()
    audit("RESOURCE_SUBMITTED", "resource", resource_id, "Submitted current version for approval", g.user["id"])
    return jsonify({"message": "Resource submitted for review."})


@knowledge_bp.get("/approvals")
@roles_required("admin", "reviewer", "steward")
def pending_approvals():
    rows = get_db().execute(
        """SELECT r.id AS resource_id,r.title,r.owner_org,r.current_version,rv.id AS version_id,rv.content,rv.change_summary,rv.created_at,
           (SELECT COUNT(*) FROM approvals a WHERE a.resource_version_id=rv.id AND a.decision='approved') AS approval_count,
           (SELECT COUNT(*) FROM approvals a WHERE a.resource_version_id=rv.id AND a.decision='rejected') AS rejection_count,
           (SELECT COUNT(*) FROM approvals a WHERE a.resource_version_id=rv.id AND a.reviewer_id=?) AS reviewed_by_me
           FROM resources r JOIN resource_versions rv ON rv.resource_id=r.id AND rv.version_number=r.current_version
           WHERE r.status='in_review' AND (r.access_level<>'restricted' OR ? IN ('admin','steward')) ORDER BY rv.created_at""", (g.user["id"], g.user["role"])
    ).fetchall()
    return jsonify({"approvals": [dict(row) for row in rows], "required_approvals": current_app_required_approvals()})


@knowledge_bp.post("/resources/<int:resource_id>/review")
@roles_required("admin", "reviewer", "steward")
def review_resource(resource_id):
    data = request.get_json(silent=True) or {}
    decision = data.get("decision")
    if decision not in ("approved", "rejected"):
        return jsonify({"error": "Decision must be approved or rejected."}), 400
    db = get_db()
    resource = db.execute("SELECT * FROM resources WHERE id=?", (resource_id,)).fetchone()
    if resource is None:
        return jsonify({"error": "Resource not found."}), 404
    if resource["status"] != "in_review":
        return jsonify({"error": "This resource is not awaiting review."}), 409
    if resource["created_by"] == g.user["id"] and g.user["role"] != "admin":
        return jsonify({"error": "Authors cannot review their own resource."}), 403
    version = db.execute("SELECT id FROM resource_versions WHERE resource_id=? AND version_number=?", (resource_id, resource["current_version"])).fetchone()
    existing = db.execute("SELECT id FROM approvals WHERE resource_version_id=? AND reviewer_id=?", (version["id"], g.user["id"])).fetchone()
    if existing:
        return jsonify({"error": "You have already recorded a decision for this version."}), 409
    db.execute(
        "INSERT INTO approvals (resource_version_id,reviewer_id,decision,comment) VALUES (?,?,?,?)",
        (version["id"], g.user["id"], decision, (data.get("comment") or "").strip()),
    )
    if decision == "rejected":
        db.execute("UPDATE resource_versions SET status='rejected' WHERE id=?", (version["id"],))
        db.execute("UPDATE resources SET status='rejected',updated_at=CURRENT_TIMESTAMP WHERE id=?", (resource_id,))
    else:
        approvals = db.execute("SELECT COUNT(*) AS n FROM approvals WHERE resource_version_id=? AND decision='approved'", (version["id"],)).fetchone()["n"]
        if approvals >= current_app_required_approvals():
            db.execute("UPDATE resource_versions SET status='approved' WHERE id=?", (version["id"],))
            db.execute("UPDATE resources SET status='approved',updated_at=CURRENT_TIMESTAMP WHERE id=?", (resource_id,))
    db.commit()
    audit("RESOURCE_REVIEWED", "resource", resource_id, f"Reviewer decision: {decision}", g.user["id"])
    status = db.execute("SELECT status FROM resources WHERE id=?", (resource_id,)).fetchone()["status"]
    return jsonify({"message": "Review decision recorded.", "resource_status": status})


@knowledge_bp.post("/resources/<int:resource_id>/contributions")
@roles_required("admin", "steward", "author")
def add_contribution(resource_id):
    data = request.get_json(silent=True) or {}
    organisation = (data.get("organisation") or "").strip()
    description = (data.get("contribution_description") or "").strip()
    if not organisation or not description:
        return jsonify({"error": "Organisation and contribution description are required."}), 400
    db = get_db()
    if db.execute("SELECT id FROM resources WHERE id=?", (resource_id,)).fetchone() is None:
        return jsonify({"error": "Resource not found."}), 404
    cursor = db.execute(
        "INSERT INTO resource_contributions (resource_id,organisation,contribution_description,permission_to_reuse) VALUES (?,?,?,?)",
        (resource_id, organisation, description, 1 if data.get("permission_to_reuse") else 0),
    )
    db.commit()
    audit("RESOURCE_CONTRIBUTION_ADDED", "resource", resource_id, f"Contribution recorded from {organisation}", g.user["id"])
    return jsonify({"id": cursor.lastrowid, "message": "Contribution recorded."}), 201


@knowledge_bp.post("/resources/<int:resource_id>/withdraw")
@roles_required("admin", "steward")
def withdraw_resource(resource_id):
    db = get_db()
    row = db.execute("SELECT id FROM resources WHERE id=?", (resource_id,)).fetchone()
    if row is None:
        return jsonify({"error": "Resource not found."}), 404
    db.execute("UPDATE resources SET status='withdrawn',updated_at=CURRENT_TIMESTAMP WHERE id=?", (resource_id,))
    db.execute("UPDATE resource_versions SET status='withdrawn' WHERE resource_id=?", (resource_id,))
    db.commit()
    audit("RESOURCE_WITHDRAWN", "resource", resource_id, "Resource withdrawn; historical versions retained", g.user["id"])
    return jsonify({"message": "Resource withdrawn. Historical versions are retained."})
