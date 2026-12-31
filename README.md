# Asterion Nexus – Coursework 2 Implementation

A component-based mobile web application prototype built with **Python, Flask, SQLite, HTML, CSS and JavaScript**. It implements the main software types and business rules modelled in Coursework 1.

## 1. Implemented components

| Coursework 1 component | Implementation in this project |
|---|---|
| Identity and Access Management | Session login, password hashing, roles and protected API endpoints |
| Knowledge Management | Resources, ownership, access levels, contributions and version history |
| Approval Management | Reviewer decisions, approval audit and two-person approval before publication |
| Specialist Management | Specialist profiles, certifications, client acceptance and booking conflict checks |
| Inspection Management | Inspection records, observations, submission and client sign-off |
| Synchronisation | Offline inspection queue in browser local storage and idempotent REST synchronisation |
| Audit Management | Audit event creation and role-restricted audit history |
| External integrations | HR, project membership and client acceptance are represented by local demonstration data / explicit confirmation where appropriate |

The implementation is intentionally a coursework prototype. It demonstrates the component boundaries and important business rules; it is not a production enterprise identity, HR or client-authorisation integration.

## 2. Requirements

- Python 3.10 or newer
- pip
- A modern browser

SQLite is included with Python; no separate database server is required.

## 3. Run locally on Windows

1. Extract the ZIP file.
2. Open the extracted `asterion_nexus` folder in Visual Studio Code.
3. Open **Terminal → New Terminal**.
4. Create and activate a virtual environment:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

   If PowerShell blocks activation, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` in that terminal, then activate again. Alternatively, use Command Prompt:

   ```cmd
   py -m venv .venv
   .venv\Scripts\activate.bat
   ```

5. Install dependencies:

   ```bash
   python -m pip install -r requirements.txt
   ```

6. Start the application:

   ```bash
   python run.py
   ```

7. Open **http://127.0.0.1:5000** in your browser.

On first run, the application creates `instance/nexus.db` and loads demonstration data automatically. Delete this database file to reset the demonstration data; it will be recreated on the next start.

## 4. Demonstration accounts

| Role | Username | Password | Main demonstration purpose |
|---|---|---|---|
| Administrator | `admin` | `admin123` | Full demonstration access and audit history |
| Author | `author` | `author123` | Create, version and submit knowledge resources |
| Reviewer 1 | `reviewer1` | `reviewer123` | First resource review decision |
| Reviewer 2 | `reviewer2` | `reviewer123` | Second resource review decision; completes publication |
| Knowledge Steward | `steward` | `steward123` | Governance, approvals and audit review |
| Project Manager | `pm` | `pm123` | Specialist profiles and bookings |
| Field Engineer | `engineer` | `engineer123` | Inspection records and observations |
| Client Representative | `client` | `client123` | Sign submitted inspections |

**Security note:** These are sample accounts for local assessment demonstrations only. Do not use these passwords in a public deployment. Change the credentials, set a strong `SECRET_KEY`, use HTTPS and configure secure cookies before exposing the application publicly.

## 5. Suggested demonstration sequence

### A. Resource versioning and approvals
1. Sign in as `author`.
2. Create a knowledge resource and save its first version.
3. Submit it for review.
4. Sign out and sign in as `reviewer1`; approve the resource.
5. Sign in as `reviewer2`; approve the same version. The resource is published after the configured two approvals.
6. Open the resource details to show version history and review decisions.

### B. Specialist eligibility and booking
1. Sign in as `pm`.
2. View the seeded specialist and certification.
3. Create a booking using the exact certification name shown on the specialist card, with client acceptance checked.
4. Try to create an overlapping booking for the same specialist. The API rejects the conflict.
5. Try a date range beyond the certification expiry or a different certification name. The API rejects it.

### C. Inspection and signed evidence
1. Sign in as `engineer` and create an inspection.
2. Add one or more observations and submit it.
3. Sign in as `client` and sign the submitted inspection using the representative's name.
4. Sign back in as `engineer`. Try adding an observation to the signed record; the API rejects it.
5. Add a separate amendment; the signed record remains unchanged.

### D. Offline queue and audit
1. In the Inspections section, enable **Simulate offline**.
2. Create an inspection. It is saved in browser local storage as a pending item.
3. Disable **Simulate offline** and select **Synchronise pending records**.
4. Sign in as `admin`, `steward` or `pm` and open Audit to show key actions.

## 6. REST API overview

All API requests and responses use JSON. Authentication is session-cookie based.

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/auth/login` | Authenticate a user |
| POST | `/api/auth/logout` | End the session |
| GET | `/api/auth/me` | Return the signed-in user |
| GET / POST | `/api/resources` | List or create resources |
| GET | `/api/resources/<id>` | Resource, versions, contributions and approvals |
| POST | `/api/resources/<id>/versions` | Create a new resource version |
| POST | `/api/resources/<id>/submit` | Submit current version for approval |
| GET | `/api/approvals` | List resources awaiting review |
| POST | `/api/resources/<id>/review` | Approve or reject a version |
| POST | `/api/resources/<id>/contributions` | Record a contribution and reuse permission |
| POST | `/api/resources/<id>/withdraw` | Withdraw while retaining history |
| GET / POST | `/api/specialists` | List or create specialist profiles |
| POST | `/api/specialists/<id>/certifications` | Add a certification |
| GET / POST | `/api/bookings` | List or create specialist bookings |
| POST | `/api/bookings/<id>/cancel` | Cancel a booking |
| GET / POST | `/api/inspections` | List or create inspections |
| GET | `/api/inspections/<id>` | Inspection details and evidence |
| POST | `/api/inspections/<id>/observations` | Add an observation |
| POST | `/api/inspections/<id>/submit` | Submit inspection |
| POST | `/api/inspections/<id>/sign` | Record client sign-off |
| POST | `/api/inspections/<id>/amendments` | Append a separate amendment to signed evidence |
| POST | `/api/inspections/sync` | Idempotently synchronise offline records |
| GET | `/api/dashboard` | Dashboard statistics |
| GET | `/api/audit` | Audit history (restricted roles) |
| GET | `/health` | Basic deployment health check |

## 7. Database model

The SQLite schema is created in `nexus/db.py`. It includes `users`, `resources`, `resource_versions`, `resource_contributions`, `approvals`, `specialists`, `certifications`, `bookings`, `inspections`, `observations`, `inspection_amendments` and `audit_events`. Foreign keys, uniqueness rules, check constraints and indexes provide database-level integrity where applicable.

## 8. Tests

Run the automated API tests with:

```bash
python -m unittest discover -s tests -v
```

## 9. Deployment notes

The app can be deployed to a Python-compatible host such as Render. For a coursework demonstration, use a persistent disk or a host that provides persistent filesystem storage for `instance/nexus.db`; otherwise SQLite data can be lost when an ephemeral deployment is replaced. Set `SECRET_KEY` to a long random value and `COOKIE_SECURE=true` when running behind HTTPS. Use a production WSGI server, for example `gunicorn`, rather than Flask's development server:

```bash
pip install gunicorn
gunicorn 'nexus:create_app()'
```

A free hosting plan may sleep or have storage limitations. Verify the host's current plan and persistent-disk options before choosing it. The local application is complete and testable without any hosting account.

## 10. Known prototype boundaries

- Authentication is implemented locally; corporate SSO and HR/project-system integrations are simulated rather than connected to live corporate services.
- The client signature is a typed sign-off confirmation, not a legally verified digital-signature service.
- Offline inspection creation and synchronisation are demonstrated with local browser storage and a client-generated unique identifier. A full encrypted offline database and advanced multi-user conflict-resolution workflow are outside this prototype.
- The application uses demonstration project and client data. Production deployment would require additional privacy, security, backup, monitoring and access-control work.
