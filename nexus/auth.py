"""Identity and access management REST endpoints."""
from flask import Blueprint, jsonify, request, session, g
from werkzeug.security import check_password_hash, generate_password_hash
from .db import get_db, audit
from .security import login_required, roles_required, user_dict

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")


@auth_bp.before_app_request
def attach_user():
    from .security import load_current_user
    load_current_user()


@auth_bp.post("/login")
def login():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""
    if not username or not password:
        return jsonify({"error": "Enter both username and password."}), 400
    user = get_db().execute("SELECT * FROM users WHERE username=? AND active=1", (username,)).fetchone()
    if user is None or not check_password_hash(user["password_hash"], password):
        return jsonify({"error": "Invalid username or password."}), 401
    session.clear()
    session["user_id"] = user["id"]
    audit("LOGIN", "user", user["id"], "User signed in", user["id"])
    return jsonify({"user": user_dict(user)})


@auth_bp.post("/logout")
@login_required
def logout():
    audit("LOGOUT", "user", g.user["id"], "User signed out", g.user["id"])
    session.clear()
    return jsonify({"message": "Signed out successfully."})


@auth_bp.get("/me")
def me():
    if g.user is None:
        return jsonify({"user": None})
    return jsonify({"user": user_dict()})


@auth_bp.get("/users")
@roles_required("admin", "steward", "project_manager")
def list_users():
    rows = get_db().execute(
        "SELECT id,username,full_name,email,role,organisation,active FROM users ORDER BY full_name"
    ).fetchall()
    return jsonify({"users": [dict(row) for row in rows]})


@auth_bp.post("/users")
@roles_required("admin")
def create_user():
    data = request.get_json(silent=True) or {}
    required = ["username", "password", "full_name", "email", "role"]
    if any(not str(data.get(field, "")).strip() for field in required):
        return jsonify({"error": "Username, password, name, email and role are required."}), 400
    allowed_roles = {"admin", "engineer", "author", "reviewer", "steward", "project_manager", "specialist", "client_representative", "partner_engineer"}
    if data["role"] not in allowed_roles:
        return jsonify({"error": "Invalid user role."}), 400
    db = get_db()
    try:
        cursor = db.execute(
            "INSERT INTO users (username,password_hash,full_name,email,role,organisation) VALUES (?,?,?,?,?,?)",
            (data["username"].strip(), generate_password_hash(data["password"]), data["full_name"].strip(), data["email"].strip().lower(), data["role"], (data.get("organisation") or "Asterion Global").strip()),
        )
        db.commit()
    except Exception as exc:
        db.rollback()
        return jsonify({"error": "Could not create user. Username or email may already exist."}), 409
    audit("USER_CREATED", "user", cursor.lastrowid, "New user account created", g.user["id"])
    return jsonify({"id": cursor.lastrowid, "message": "User created."}), 201
