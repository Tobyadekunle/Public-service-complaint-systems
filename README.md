# Public Service Complaint Management System

A Flask web application that lets residents submit and track public-service complaints while keeping departmental ownership, transfer history, response deadlines, escalations, and resolution evidence accountable and auditable.

## Features

- **Day 1 — Data model & setup:** Six SQLAlchemy models (`User`, `Department`, `Complaint`, `Transfer`, `Escalation`, `ComplaintUpdate`), configuration, and idempotent seed script.
- **Day 2 — Auth & intake:** Resident registration (always assigned `resident` role), login/logout with CSRF and open-redirect protection, automatic `PSC-YYYY-NNNN` reference generation, 72-hour UTC response deadline, and category-to-department routing.
- **Day 3 — Officer workflow:** Department-scoped dashboard (filters: Open, Overdue, Resolved, All), starting work, Public vs. Internal updates, department transfers with reason & preserved history, complaint resolution with validated PNG/JPG/PDF evidence (extension + magic-byte check, random filenames, login-protected serving).
- **Day 4 — Deadline escalation:** Idempotent overdue escalation (`UniqueConstraint(complaint_id, deadline)`), automatic closure of active escalations on resolve or transfer, APScheduler background checks, and admin escalations UI with manual check and acknowledgement.
- **Day 5 — Reporting, admin management & tracking:** Admin analytics dashboard (`/admin/reports`), formula-safe CSV export (`/admin/reports/export.csv`), department management (`/admin/departments`), staff account management (`/admin/users`), resident reference-number lookup (`/resident/track`), and end-to-end Test A / Test B verification.

## Tech Stack

- Python, Flask, Flask-SQLAlchemy, Flask-Login, Flask-WTF, WTForms
- SQLite
- APScheduler
- unittest

## Local Setup

```powershell
python -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt
python seed.py
python app.py
```

Open `http://127.0.0.1:5000` in your browser.

## Seeded Test Accounts

| Role | Email | Password | Department |
|---|---|---|---|
| Resident | `resident1@example.com` | `Password123!` | — |
| Officer | `officer1@example.com` | `Password123!` | Works Department |
| Officer | `officer2@example.com` | `Password123!` | Water Department |
| Officer | `officer3@example.com` | `Password123!` | Maintenance Department |
| Admin | `admin@example.com` | `AdminPass123!` | — |

## Running Tests

```powershell
.\venv\Scripts\python.exe -m unittest discover -s tests -v
```
