"""Specialist eligibility, certification and booking REST endpoints."""
from datetime import date
from flask import Blueprint, jsonify, request, g
from .db import get_db, audit
from .security import login_required, roles_required

specialists_bp = Blueprint("specialists", __name__, url_prefix="/api")


def valid_iso_date(value):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


@specialists_bp.get("/specialists")
@login_required
def list_specialists():
    db = get_db()
    specialists = db.execute("SELECT * FROM specialists ORDER BY full_name").fetchall()
    result = []
    for specialist in specialists:
        item = dict(specialist)
        item["certifications"] = [dict(row) for row in db.execute(
            "SELECT * FROM certifications WHERE specialist_id=? ORDER BY expires_on", (specialist["id"],)
        ).fetchall()]
        item["upcoming_bookings"] = [dict(row) for row in db.execute(
            "SELECT id,project_name,client_name,start_date,end_date,status FROM bookings WHERE specialist_id=? AND status='confirmed' AND end_date>=? ORDER BY start_date",
            (specialist["id"], date.today().isoformat()),
        ).fetchall()]
        result.append(item)
    return jsonify({"specialists": result})


@specialists_bp.post("/specialists")
@roles_required("admin", "project_manager", "steward")
def create_specialist():
    data = request.get_json(silent=True) or {}
    full_name = (data.get("full_name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    office = (data.get("office") or "").strip()
    try:
        experience = float(data.get("experience_years", 0))
    except (TypeError, ValueError):
        return jsonify({"error": "Experience must be a number."}), 400
    if not full_name or not email or not office or experience < 0:
        return jsonify({"error": "Name, email, office and non-negative experience are required."}), 400
    db = get_db()
    try:
        cursor = db.execute(
            "INSERT INTO specialists (full_name,email,office,experience_years) VALUES (?,?,?,?)",
            (full_name, email, office, experience),
        )
        db.commit()
    except Exception:
        db.rollback()
        return jsonify({"error": "Could not add specialist. The email may already be registered."}), 409
    audit("SPECIALIST_CREATED", "specialist", cursor.lastrowid, f"Added specialist {full_name}", g.user["id"])
    return jsonify({"id": cursor.lastrowid, "message": "Specialist profile created."}), 201


@specialists_bp.post("/specialists/<int:specialist_id>/certifications")
@roles_required("admin", "project_manager", "steward")
def add_certification(specialist_id):
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    issued_on = valid_iso_date(data.get("issued_on"))
    expires_on = valid_iso_date(data.get("expires_on"))
    if not name or not issued_on or not expires_on or expires_on < issued_on:
        return jsonify({"error": "Provide a certification name and valid issue/expiry dates."}), 400
    db = get_db()
    if db.execute("SELECT id FROM specialists WHERE id=?", (specialist_id,)).fetchone() is None:
        return jsonify({"error": "Specialist not found."}), 404
    cursor = db.execute(
        "INSERT INTO certifications (specialist_id,name,issued_on,expires_on) VALUES (?,?,?,?)",
        (specialist_id, name, issued_on.isoformat(), expires_on.isoformat()),
    )
    db.commit()
    audit("CERTIFICATION_ADDED", "specialist", specialist_id, f"Added certification: {name}", g.user["id"])
    return jsonify({"id": cursor.lastrowid, "message": "Certification added."}), 201


@specialists_bp.get("/bookings")
@login_required
def list_bookings():
    rows = get_db().execute(
        """SELECT b.*,s.full_name AS specialist_name FROM bookings b
           JOIN specialists s ON s.id=b.specialist_id ORDER BY b.start_date DESC"""
    ).fetchall()
    return jsonify({"bookings": [dict(row) for row in rows]})


@specialists_bp.post("/bookings")
@roles_required("admin", "project_manager", "steward")
def create_booking():
    data = request.get_json(silent=True) or {}
    try:
        specialist_id = int(data.get("specialist_id"))
    except (TypeError, ValueError):
        return jsonify({"error": "Select a valid specialist."}), 400
    project_name = (data.get("project_name") or "").strip()
    client_name = (data.get("client_name") or "").strip()
    required_cert = (data.get("required_certification") or "").strip()
    start = valid_iso_date(data.get("start_date"))
    end = valid_iso_date(data.get("end_date"))
    accepted = data.get("client_accepted") is True or data.get("client_accepted") == 1
    try:
        minimum_experience = float(data.get("minimum_experience_years", 0))
    except (TypeError, ValueError):
        return jsonify({"error": "Minimum experience must be a number."}), 400
    if minimum_experience < 0:
        return jsonify({"error": "Minimum experience cannot be negative."}), 400
    if not all([project_name, client_name, required_cert, start, end]) or end < start:
        return jsonify({"error": "Project, client, required certification and a valid date range are required."}), 400
    if not accepted:
        return jsonify({"error": "Client acceptance must be recorded before confirming a specialist booking."}), 409
    db = get_db()
    specialist = db.execute("SELECT * FROM specialists WHERE id=? AND active=1", (specialist_id,)).fetchone()
    if specialist is None:
        return jsonify({"error": "Specialist is unavailable or inactive."}), 404
    if specialist["experience_years"] < minimum_experience:
        return jsonify({"error": f"The specialist has {specialist['experience_years']} years of experience; {minimum_experience} are required."}), 409
    certification = db.execute(
        """SELECT id FROM certifications WHERE specialist_id=? AND lower(name)=lower(?)
           AND issued_on<=? AND expires_on>=? LIMIT 1""",
        (specialist_id, required_cert, start.isoformat(), end.isoformat()),
    ).fetchone()
    if certification is None:
        return jsonify({"error": "The specialist does not hold the required certification valid for the full assignment period."}), 409
    conflict = db.execute(
        """SELECT id,project_name FROM bookings WHERE specialist_id=? AND status='confirmed'
           AND start_date<=? AND end_date>=? LIMIT 1""",
        (specialist_id, end.isoformat(), start.isoformat()),
    ).fetchone()
    if conflict:
        return jsonify({"error": f"Booking conflicts with confirmed project: {conflict['project_name']}."}), 409
    cursor = db.execute(
        "INSERT INTO bookings (specialist_id,project_name,client_name,start_date,end_date,required_certification,minimum_experience_years,client_accepted,created_by) VALUES (?,?,?,?,?,?,?,1,?)",
        (specialist_id, project_name, client_name, start.isoformat(), end.isoformat(), required_cert, minimum_experience, g.user["id"]),
    )
    db.commit()
    audit("SPECIALIST_BOOKED", "booking", cursor.lastrowid, f"Booked {specialist['full_name']} for {project_name}", g.user["id"])
    return jsonify({"id": cursor.lastrowid, "message": "Specialist booking confirmed."}), 201


@specialists_bp.post("/bookings/<int:booking_id>/cancel")
@roles_required("admin", "project_manager", "steward")
def cancel_booking(booking_id):
    db = get_db()
    row = db.execute("SELECT id FROM bookings WHERE id=?", (booking_id,)).fetchone()
    if row is None:
        return jsonify({"error": "Booking not found."}), 404
    db.execute("UPDATE bookings SET status='cancelled' WHERE id=?", (booking_id,))
    db.commit()
    audit("BOOKING_CANCELLED", "booking", booking_id, "Booking cancelled", g.user["id"])
    return jsonify({"message": "Booking cancelled."})
