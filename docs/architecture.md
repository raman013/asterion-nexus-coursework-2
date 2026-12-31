# Asterion Nexus – Implementation Architecture

## Runtime view

```mermaid
flowchart TB
    U[Employee / Partner / Project Manager / Client] --> UI[Responsive browser UI\nHTML, CSS, JavaScript]
    UI --> API[Flask REST API]
    API --> IAM[Identity and Access]
    API --> KM[Knowledge Management]
    API --> AM[Approval Management]
    API --> SM[Specialist Management]
    API --> IM[Inspection Management]
    API --> SY[Offline Synchronisation]
    API --> AU[Audit Management]
    IAM --> DB[(SQLite)]
    KM --> DB
    AM --> DB
    SM --> DB
    IM --> DB
    SY --> DB
    AU --> DB
    UI -. queued inspections .-> LS[(Browser localStorage)]
```

## Type-model implementation mapping

| Type from Coursework 1 | SQLite table / implementation |
|---|---|
| User, EmployeeProfile, PartnerProfile | `users` (role and organisation attributes separate from authentication hash) |
| KnowledgeResource | `resources` |
| ResourceVersion | `resource_versions` |
| ResourceContribution | `resource_contributions` |
| Review, ApprovalDecision | `approvals` and resource status transitions |
| SpecialistProfile | `specialists` |
| Certification | `certifications` |
| Assignment, Booking, ClientAcceptance | `bookings` with client acceptance and eligibility validation |
| InspectionRecord | `inspections` |
| Observation | `observations` |
| ClientSignature | `inspections.client_signature` and `signed_at` |
| Inspection amendment | `inspection_amendments` |
| AuditEvent, AuditService | `audit_events` and `nexus/db.py::audit` |

## Main business invariants implemented

1. Protected API operations require a valid authenticated session and permitted role.
2. A resource version moves from draft to review and then to approved or rejected. The default configuration requires two distinct reviewer approvals before publication.
3. The author cannot review their own resource unless acting as administrator.
4. A specialist booking is rejected unless a matching certification is valid through the full assignment period and client acceptance is recorded.
5. A specialist cannot have overlapping confirmed bookings.
6. A submitted inspection can be signed by a client representative. A signed inspection cannot be edited; later information is appended as an amendment.
7. Offline records carry a client-generated unique identifier. Repeated synchronisation requests return the existing record rather than create a duplicate.
8. Important operations create audit events.

## Component interfaces

The browser uses JSON REST endpoints under `/api`. Each Flask blueprint owns a business capability: `auth.py`, `knowledge.py`, `specialists.py`, `inspections.py`, `dashboard.py` and `audit.py`. Shared authentication/role checks are in `security.py`; persistence and audit recording are in `db.py`.
