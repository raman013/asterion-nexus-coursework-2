"""Summary endpoint for the Nexus overview dashboard."""
from flask import Blueprint, jsonify, g
from .db import get_db
from .security import login_required

dashboard_bp = Blueprint("dashboard", __name__, url_prefix="/api")


@dashboard_bp.get("/dashboard")
@login_required
def dashboard():
    db = get_db()
    counts = {
        "resources": db.execute("SELECT COUNT(*) FROM resources").fetchone()[0],
        "pending_approvals": db.execute("SELECT COUNT(*) FROM resources WHERE status='in_review'").fetchone()[0],
        "approved_resources": db.execute("SELECT COUNT(*) FROM resources WHERE status='approved'").fetchone()[0],
        "specialists": db.execute("SELECT COUNT(*) FROM specialists WHERE active=1").fetchone()[0],
        "confirmed_bookings": db.execute("SELECT COUNT(*) FROM bookings WHERE status='confirmed'").fetchone()[0],
        "inspections": db.execute("SELECT COUNT(*) FROM inspections").fetchone()[0],
        "signed_inspections": db.execute("SELECT COUNT(*) FROM inspections WHERE status='signed'").fetchone()[0],
    }
    activities = db.execute(
        """SELECT a.*,u.full_name AS user_name FROM audit_events a
           LEFT JOIN users u ON u.id=a.user_id ORDER BY a.created_at DESC,a.id DESC LIMIT 8"""
    ).fetchall()
    return jsonify({"counts": counts, "recent_activity": [dict(row) for row in activities], "current_user": {"name": g.user["full_name"], "role": g.user["role"]}})
