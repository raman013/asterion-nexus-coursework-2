"""Authentication and role checks used by REST API components."""
from functools import wraps
from flask import g, jsonify, session
from .db import get_db


def load_current_user():
    user_id = session.get("user_id")
    g.user = None
    if user_id:
        g.user = get_db().execute(
            "SELECT id,username,full_name,email,role,organisation,active FROM users WHERE id=?",
            (user_id,),
        ).fetchone()
        if g.user is None or not g.user["active"]:
            session.clear()
            g.user = None


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if getattr(g, "user", None) is None:
            return jsonify({"error": "Authentication required. Please sign in."}), 401
        return view(*args, **kwargs)
    return wrapped


def roles_required(*roles):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if getattr(g, "user", None) is None:
                return jsonify({"error": "Authentication required. Please sign in."}), 401
            if g.user["role"] not in roles:
                return jsonify({"error": "Your role is not permitted to perform this action."}), 403
            return view(*args, **kwargs)
        return wrapped
    return decorator


def user_dict(row=None):
    row = row or getattr(g, "user", None)
    if row is None:
        return None
    return {key: row[key] for key in ("id", "username", "full_name", "email", "role", "organisation")}
