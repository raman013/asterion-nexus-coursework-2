"""Asterion Nexus Flask application factory."""
import os
from pathlib import Path
from dotenv import load_dotenv
from flask import Flask, jsonify, send_from_directory
from .db import init_db, close_db
from .auth import auth_bp
from .knowledge import knowledge_bp
from .specialists import specialists_bp
from .inspections import inspections_bp
from .dashboard import dashboard_bp
from .audit import audit_bp

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")
FRONTEND_DIR = BASE_DIR / "frontend"


def create_app(test_config=None):
    app = Flask(__name__, static_folder=str(FRONTEND_DIR), static_url_path="/static")
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY", "change-this-secret-before-deployment"),
        DATABASE_PATH=os.environ.get("DATABASE_PATH", str(BASE_DIR / "instance" / "nexus.db")),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "false").lower() == "true",
        REQUIRED_RESOURCE_APPROVALS=2,
    )
    if test_config:
        app.config.update(test_config)

    os.makedirs(os.path.dirname(app.config["DATABASE_PATH"]) or ".", exist_ok=True)

    app.register_blueprint(auth_bp)
    app.register_blueprint(knowledge_bp)
    app.register_blueprint(specialists_bp)
    app.register_blueprint(inspections_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(audit_bp)
    app.teardown_appcontext(close_db)

    @app.get("/")
    def index():
        return send_from_directory(FRONTEND_DIR, "index.html")

    @app.get("/service-worker.js")
    def service_worker():
        response = send_from_directory(FRONTEND_DIR, "service-worker.js")
        response.headers["Service-Worker-Allowed"] = "/"
        response.headers["Cache-Control"] = "no-cache"
        return response

    @app.get("/health")
    def health():
        return jsonify({"status": "ok", "application": "Asterion Nexus"})

    @app.errorhandler(404)
    def not_found(_error):
        return jsonify({"error": "The requested endpoint was not found."}), 404

    @app.errorhandler(500)
    def server_error(_error):
        return jsonify({"error": "An unexpected server error occurred."}), 500

    with app.app_context():
        init_db()

    return app
