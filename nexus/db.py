"""SQLite connection management, schema creation and demonstration seed data."""
import sqlite3
from datetime import date, timedelta
from flask import current_app, g
from werkzeug.security import generate_password_hash

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    role TEXT NOT NULL CHECK(role IN ('admin','engineer','author','reviewer','steward','project_manager','specialist','client_representative','partner_engineer')),
    organisation TEXT NOT NULL DEFAULT 'Asterion Global',
    active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS resources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT 'Procedure',
    owner_org TEXT NOT NULL DEFAULT 'Asterion Global',
    access_level TEXT NOT NULL DEFAULT 'internal' CHECK(access_level IN ('internal','project','restricted')),
    project_name TEXT,
    status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','in_review','approved','rejected','withdrawn')),
    created_by INTEGER NOT NULL REFERENCES users(id),
    current_version INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS resource_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    resource_id INTEGER NOT NULL REFERENCES resources(id) ON DELETE CASCADE,
    version_number INTEGER NOT NULL,
    content TEXT NOT NULL,
    change_summary TEXT NOT NULL DEFAULT 'Initial version',
    status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','in_review','approved','rejected','withdrawn')),
    created_by INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(resource_id, version_number)
);
CREATE TABLE IF NOT EXISTS resource_contributions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    resource_id INTEGER NOT NULL REFERENCES resources(id) ON DELETE CASCADE,
    organisation TEXT NOT NULL,
    contribution_description TEXT NOT NULL,
    permission_to_reuse INTEGER NOT NULL DEFAULT 0 CHECK(permission_to_reuse IN (0,1)),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS approvals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    resource_version_id INTEGER NOT NULL REFERENCES resource_versions(id) ON DELETE CASCADE,
    reviewer_id INTEGER NOT NULL REFERENCES users(id),
    decision TEXT NOT NULL CHECK(decision IN ('approved','rejected')),
    comment TEXT NOT NULL DEFAULT '',
    decided_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(resource_version_id, reviewer_id)
);
CREATE TABLE IF NOT EXISTS specialists (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    office TEXT NOT NULL,
    experience_years REAL NOT NULL DEFAULT 0 CHECK(experience_years >= 0),
    active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS certifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    specialist_id INTEGER NOT NULL REFERENCES specialists(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    issued_on TEXT NOT NULL,
    expires_on TEXT NOT NULL,
    CHECK(expires_on >= issued_on)
);
CREATE TABLE IF NOT EXISTS bookings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    specialist_id INTEGER NOT NULL REFERENCES specialists(id),
    project_name TEXT NOT NULL,
    client_name TEXT NOT NULL,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    required_certification TEXT NOT NULL,
    minimum_experience_years REAL NOT NULL DEFAULT 0 CHECK(minimum_experience_years >= 0),
    client_accepted INTEGER NOT NULL DEFAULT 0 CHECK(client_accepted IN (0,1)),
    status TEXT NOT NULL DEFAULT 'confirmed' CHECK(status IN ('confirmed','cancelled')),
    created_by INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK(end_date >= start_date)
);
CREATE TABLE IF NOT EXISTS inspections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    client_uuid TEXT NOT NULL UNIQUE,
    project_name TEXT NOT NULL,
    site TEXT NOT NULL,
    inspector_id INTEGER NOT NULL REFERENCES users(id),
    guidance_reference TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','submitted','signed')),
    client_signature TEXT,
    signed_at TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS observations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    inspection_id INTEGER NOT NULL REFERENCES inspections(id) ON DELETE CASCADE,
    observation_text TEXT NOT NULL,
    severity TEXT NOT NULL DEFAULT 'medium' CHECK(severity IN ('low','medium','high','critical')),
    created_by INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS inspection_amendments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    inspection_id INTEGER NOT NULL REFERENCES inspections(id),
    amendment_text TEXT NOT NULL,
    amended_by INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS audit_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER REFERENCES users(id),
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id INTEGER,
    details TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_resources_status ON resources(status);
CREATE INDEX IF NOT EXISTS idx_resource_versions_resource ON resource_versions(resource_id, version_number);
CREATE INDEX IF NOT EXISTS idx_bookings_specialist_dates ON bookings(specialist_id, start_date, end_date, status);
CREATE INDEX IF NOT EXISTS idx_inspections_project ON inspections(project_name);
CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_events(created_at DESC);
"""


def get_db():
    if "db" not in g:
        connection = sqlite3.connect(current_app.config["DATABASE_PATH"])
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 5000")
        g.db = connection
    return g.db


def close_db(_error=None):
    connection = g.pop("db", None)
    if connection is not None:
        connection.close()


def audit(action, entity_type, entity_id=None, details="", user_id=None):
    db = get_db()
    db.execute(
        "INSERT INTO audit_events (user_id, action, entity_type, entity_id, details) VALUES (?, ?, ?, ?, ?)",
        (user_id, action, entity_type, entity_id, details[:1000]),
    )
    db.commit()


def init_db():
    db = get_db()
    db.executescript(SCHEMA)
    db.commit()
    if db.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"] == 0:
        seed_demo_data(db)


def seed_demo_data(db):
    demo_users = [
        ("admin", "admin123", "Nexus Administrator", "admin@asterion.example", "admin"),
        ("author", "author123", "Asha Author", "asha@asterion.example", "author"),
        ("reviewer1", "reviewer123", "Ravi Reviewer", "ravi@asterion.example", "reviewer"),
        ("reviewer2", "reviewer123", "Mina Reviewer", "mina@asterion.example", "reviewer"),
        ("steward", "steward123", "Knowledge Steward", "steward@asterion.example", "steward"),
        ("pm", "pm123", "Project Manager", "pm@asterion.example", "project_manager"),
        ("engineer", "engineer123", "Field Engineer", "engineer@asterion.example", "engineer"),
        ("client", "client123", "Client Representative", "client@client.example", "client_representative"),
    ]
    for username, password, full_name, email, role in demo_users:
        db.execute(
            "INSERT INTO users (username,password_hash,full_name,email,role) VALUES (?,?,?,?,?)",
            (username, generate_password_hash(password), full_name, email, role),
        )

    author_id = db.execute("SELECT id FROM users WHERE username='author'").fetchone()[0]
    reviewer_id = db.execute("SELECT id FROM users WHERE username='reviewer1'").fetchone()[0]
    today = date.today()
    approved_resource = db.execute(
        "INSERT INTO resources (title,description,category,owner_org,access_level,status,created_by) VALUES (?,?,?,?,?,'approved',?)",
        ("Pressure System Inspection Procedure", "Approved guidance for routine pressure-system inspections.", "Procedure", "Asterion Global", "internal", author_id),
    ).lastrowid
    v1 = db.execute(
        "INSERT INTO resource_versions (resource_id,version_number,content,change_summary,status,created_by) VALUES (?,?,?,?,?,?)",
        (approved_resource, 1, "1. Confirm the equipment identity.\n2. Inspect the pressure indicators.\n3. Record findings and escalate any unsafe condition.", "Initial approved procedure", "approved", author_id),
    ).lastrowid
    db.execute(
        "INSERT INTO approvals (resource_version_id,reviewer_id,decision,comment) VALUES (?,?,?,?)",
        (v1, reviewer_id, "approved", "Approved demonstration resource."),
    )
    pending_resource = db.execute(
        "INSERT INTO resources (title,description,category,owner_org,access_level,status,created_by) VALUES (?,?,?,?,?,'in_review',?)",
        ("Field Equipment Verification Checklist", "Checklist requiring independent review before publication.", "Checklist", "Asterion Global", "project", author_id),
    ).lastrowid
    db.execute(
        "INSERT INTO resource_versions (resource_id,version_number,content,change_summary,status,created_by) VALUES (?,?,?,?,?,?)",
        (pending_resource, 1, "Verify equipment serial number, calibration status and installation conditions.", "Initial submission for review", "in_review", author_id),
    )

    specialist_id = db.execute(
        "INSERT INTO specialists (full_name,email,office,experience_years) VALUES (?,?,?,?)",
        ("Dr. Elena Morris", "elena.morris@asterion.example", "London", 9.5),
    ).lastrowid
    db.execute(
        "INSERT INTO certifications (specialist_id,name,issued_on,expires_on) VALUES (?,?,?,?)",
        (specialist_id, "Pressure Systems Inspector", (today - timedelta(days=200)).isoformat(), (today + timedelta(days=500)).isoformat()),
    )
    second_specialist = db.execute(
        "INSERT INTO specialists (full_name,email,office,experience_years) VALUES (?,?,?,?)",
        ("Daniel Chen", "daniel.chen@asterion.example", "Singapore", 6.0),
    ).lastrowid
    db.execute(
        "INSERT INTO certifications (specialist_id,name,issued_on,expires_on) VALUES (?,?,?,?)",
        (second_specialist, "Electrical Safety Inspection", (today - timedelta(days=300)).isoformat(), (today + timedelta(days=250)).isoformat()),
    )
    db.commit()
