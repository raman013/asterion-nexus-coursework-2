"""Inspection records, signed evidence, amendments and offline synchronisation."""
import uuid
from flask import Blueprint, jsonify, request, g
from .db import get_db, audit
from .security import login_required, roles_required

inspections_bp = Blueprint("inspections", __name__, url_prefix="/api")


def create_inspection(data, inspector_id, from_sync=False):
    db = get_db()
    client_uuid = (data.get("client_uuid") or str(uuid.uuid4())).strip()
    existing = db.execute("SELECT id FROM inspections WHERE client_uuid=?", (client_uuid,)).fetchone()
    if existing:
        return existing["id"], True, None
    project_name = (data.get("project_name") or "").strip()
    site = (data.get("site") or "").strip()
    if not project_name or not site:
        return None, False, "Project name and inspection site are required."
    cursor = db.execute(
        "INSERT INTO inspections (client_uuid,project_name,site,inspector_id,guidance_reference) VALUES (?,?,?,?,?)",
        (client_uuid, project_name, site, inspector_id, (data.get("guidance_reference") or "").strip()),
    )
    inspection_id = cursor.lastrowid
    observations = data.get("observations") or []
    for item in observations:
        if isinstance(item, dict):
            observation_text = (item.get("observation_text") or item.get("text") or "").strip()
            severity = item.get("severity", "medium")
        else:
            observation_text = str(item).strip()
            severity = "medium"
        if observation_text and severity in ("low", "medium", "high", "critical"):
            db.execute(
                "INSERT INTO observations (inspection_id,observation_text,severity,created_by) VALUES (?,?,?,?)",
                (inspection_id, observation_text, severity, inspector_id),
            )
    db.commit()
    audit("INSPECTION_CREATED", "inspection", inspection_id, "Inspection record created" + (" via offline sync" if from_sync else ""), inspector_id)
    return inspection_id, False, None


@inspections_bp.get("/inspections")
@login_required
def list_inspections():
    rows = get_db().execute(
        """SELECT i.*,u.full_name AS inspector_name,
           (SELECT COUNT(*) FROM observations o WHERE o.inspection_id=i.id) AS observation_count,
           (SELECT COUNT(*) FROM inspection_amendments a WHERE a.inspection_id=i.id) AS amendment_count
           FROM inspections i JOIN users u ON u.id=i.inspector_id ORDER BY i.created_at DESC"""
    ).fetchall()
    return jsonify({"inspections": [dict(row) for row in rows]})


@inspections_bp.post("/inspections")
@roles_required("admin", "engineer", "project_manager", "steward")
def create_inspection_endpoint():
    data = request.get_json(silent=True) or {}
    inspection_id, duplicate, error = create_inspection(data, g.user["id"])
    if error:
        return jsonify({"error": error}), 400
    return jsonify({"id": inspection_id, "duplicate": duplicate, "message": "Existing inspection returned; duplicate was not created." if duplicate else "Inspection created."}), 200 if duplicate else 201


@inspections_bp.get("/inspections/<int:inspection_id>")
@login_required
def inspection_detail(inspection_id):
    db = get_db()
    inspection = db.execute(
        "SELECT i.*,u.full_name AS inspector_name FROM inspections i JOIN users u ON u.id=i.inspector_id WHERE i.id=?",
        (inspection_id,),
    ).fetchone()
    if inspection is None:
        return jsonify({"error": "Inspection not found."}), 404
    observations = db.execute("SELECT o.*,u.full_name AS author_name FROM observations o JOIN users u ON u.id=o.created_by WHERE o.inspection_id=? ORDER BY o.created_at", (inspection_id,)).fetchall()
    amendments = db.execute("SELECT a.*,u.full_name AS author_name FROM inspection_amendments a JOIN users u ON u.id=a.amended_by WHERE a.inspection_id=? ORDER BY a.created_at", (inspection_id,)).fetchall()
    return jsonify({"inspection": dict(inspection), "observations": [dict(row) for row in observations], "amendments": [dict(row) for row in amendments]})


@inspections_bp.post("/inspections/<int:inspection_id>/observations")
@roles_required("admin", "engineer", "project_manager", "steward")
def add_observation(inspection_id):
    data = request.get_json(silent=True) or {}
    text = (data.get("observation_text") or "").strip()
    severity = data.get("severity", "medium")
    if not text or severity not in ("low", "medium", "high", "critical"):
        return jsonify({"error": "Provide an observation and valid severity."}), 400
    db = get_db()
    inspection = db.execute("SELECT status FROM inspections WHERE id=?", (inspection_id,)).fetchone()
    if inspection is None:
        return jsonify({"error": "Inspection not found."}), 404
    if inspection["status"] == "signed":
        return jsonify({"error": "Signed inspection evidence is immutable. Record a separate amendment instead."}), 409
    cursor = db.execute(
        "INSERT INTO observations (inspection_id,observation_text,severity,created_by) VALUES (?,?,?,?)",
        (inspection_id, text, severity, g.user["id"]),
    )
    db.execute("UPDATE inspections SET updated_at=CURRENT_TIMESTAMP WHERE id=?", (inspection_id,))
    db.commit()
    audit("OBSERVATION_ADDED", "inspection", inspection_id, f"Added {severity} observation", g.user["id"])
    return jsonify({"id": cursor.lastrowid, "message": "Observation added."}), 201


@inspections_bp.post("/inspections/<int:inspection_id>/submit")
@roles_required("admin", "engineer", "project_manager", "steward")
def submit_inspection(inspection_id):
    db = get_db()
    row = db.execute("SELECT status FROM inspections WHERE id=?", (inspection_id,)).fetchone()
    if row is None:
        return jsonify({"error": "Inspection not found."}), 404
    if row["status"] == "signed":
        return jsonify({"error": "Signed inspections cannot be resubmitted."}), 409
    db.execute("UPDATE inspections SET status='submitted',updated_at=CURRENT_TIMESTAMP WHERE id=?", (inspection_id,))
    db.commit()
    audit("INSPECTION_SUBMITTED", "inspection", inspection_id, "Inspection submitted for client sign-off", g.user["id"])
    return jsonify({"message": "Inspection submitted for client sign-off."})


@inspections_bp.post("/inspections/<int:inspection_id>/sign")
@roles_required("admin", "client_representative")
def sign_inspection(inspection_id):
    data = request.get_json(silent=True) or {}
    signature = (data.get("client_signature") or "").strip()
    if not signature:
        return jsonify({"error": "Enter the client representative's name as a signature confirmation."}), 400
    db = get_db()
    row = db.execute("SELECT status FROM inspections WHERE id=?", (inspection_id,)).fetchone()
    if row is None:
        return jsonify({"error": "Inspection not found."}), 404
    if row["status"] != "submitted":
        return jsonify({"error": "Only submitted inspections can be signed."}), 409
    db.execute("UPDATE inspections SET status='signed',client_signature=?,signed_at=CURRENT_TIMESTAMP,updated_at=CURRENT_TIMESTAMP WHERE id=?", (signature, inspection_id))
    db.commit()
    audit("INSPECTION_SIGNED", "inspection", inspection_id, f"Client sign-off recorded for {signature}", g.user["id"])
    return jsonify({"message": "Client sign-off recorded. The signed inspection is now locked."})


@inspections_bp.post("/inspections/<int:inspection_id>/amendments")
@roles_required("admin", "engineer", "project_manager", "steward")
def add_amendment(inspection_id):
    data = request.get_json(silent=True) or {}
    text = (data.get("amendment_text") or "").strip()
    if not text:
        return jsonify({"error": "Amendment text is required."}), 400
    db = get_db()
    row = db.execute("SELECT status FROM inspections WHERE id=?", (inspection_id,)).fetchone()
    if row is None:
        return jsonify({"error": "Inspection not found."}), 404
    if row["status"] != "signed":
        return jsonify({"error": "Separate amendments are reserved for signed inspection records."}), 409
    cursor = db.execute(
        "INSERT INTO inspection_amendments (inspection_id,amendment_text,amended_by) VALUES (?,?,?)",
        (inspection_id, text, g.user["id"]),
    )
    db.commit()
    audit("INSPECTION_AMENDED", "inspection", inspection_id, "Added separate amendment; signed evidence unchanged", g.user["id"])
    return jsonify({"id": cursor.lastrowid, "message": "Amendment recorded separately; signed evidence remains unchanged."}), 201


@inspections_bp.post("/inspections/sync")
@roles_required("admin", "engineer", "project_manager", "steward")
def synchronise_inspections():
    data = request.get_json(silent=True) or {}
    records = data.get("records")
    if not isinstance(records, list):
        return jsonify({"error": "The sync request must contain a records array."}), 400
    synced, duplicates, errors = [], [], []
    for index, item in enumerate(records):
        if not isinstance(item, dict):
            errors.append({"index": index, "error": "Record must be an object."})
            continue
        inspection_id, duplicate, error = create_inspection(item, g.user["id"], from_sync=True)
        if error:
            errors.append({"index": index, "error": error})
        elif duplicate:
            duplicates.append({"client_uuid": item.get("client_uuid"), "inspection_id": inspection_id})
        else:
            synced.append({"client_uuid": item.get("client_uuid"), "inspection_id": inspection_id})
    return jsonify({"synced": synced, "duplicates": duplicates, "errors": errors, "message": "Offline synchronisation completed."}), 200
