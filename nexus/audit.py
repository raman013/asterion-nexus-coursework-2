"""Audit history query endpoint."""
from flask import Blueprint, jsonify, request
from .db import get_db
from .security import roles_required

audit_bp = Blueprint("audit", __name__, url_prefix="/api")


@audit_bp.get("/audit")
@roles_required("admin", "steward", "project_manager")
def audit_history():
    limit = request.args.get("limit", "100")
    try:
        limit = max(1, min(int(limit), 250))
    except ValueError:
        limit = 100
    rows = get_db().execute(
        """SELECT a.*,u.full_name AS user_name,u.role AS user_role
           FROM audit_events a LEFT JOIN users u ON u.id=a.user_id
           ORDER BY a.created_at DESC,a.id DESC LIMIT ?""", (limit,)
    ).fetchall()
    return jsonify({"events": [dict(row) for row in rows]})
