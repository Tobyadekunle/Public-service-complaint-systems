"""Category routing and complaint creation."""
from datetime import datetime, timedelta, timezone

from flask import current_app
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from models import db, Complaint, Department

# Each complaint category is routed to exactly one department.
CATEGORY_DEPARTMENT = {
    "Road damage": "Works Department",
    "Bridge damage": "Works Department",
    "Streetlight or public lighting fault": "Electrical Department",
    "Blocked drainage": "Environmental Department",
    "Waste-related issue": "Environmental Department",
    "Water supply or pipeline problem": "Water Department",
    "Public building or facility damage": "Maintenance Department",
}

CATEGORIES = list(CATEGORY_DEPARTMENT)

DEFAULT_DEADLINE_HOURS = 72
MAX_REFERENCE_RETRIES = 5


def get_department_for_category(category):
    """Return the Department responsible for a category, or None."""
    name = CATEGORY_DEPARTMENT.get(category)
    if name is None:
        return None
    return Department.query.filter_by(department_name=name).first()


def next_reference_number(now=None):
    """Return the next reference number, e.g. PSC-2027-0001."""
    now = now or datetime.now(timezone.utc)
    prefix = f"PSC-{now.year}-"
    last = (
        Complaint.query.filter(Complaint.reference_number.like(f"{prefix}%"))
        .order_by(func.length(Complaint.reference_number).desc(),
                  Complaint.reference_number.desc())
        .first()
    )
    sequence = int(last.reference_number.rsplit("-", 1)[1]) + 1 if last else 1
    return f"{prefix}{sequence:04d}"


def compute_deadline(now=None):
    now = now or datetime.now(timezone.utc)
    hours = current_app.config.get("COMPLAINT_DEADLINE_HOURS", DEFAULT_DEADLINE_HOURS)
    return now + timedelta(hours=hours)


def create_complaint(resident, title, category, description, location):
    """Create a complaint, route it to its department and set its deadline."""
    if category not in CATEGORY_DEPARTMENT:
        raise ValueError(f"Unknown complaint category: {category!r}")

    department = get_department_for_category(category)
    now = datetime.now(timezone.utc)

    for _ in range(MAX_REFERENCE_RETRIES):
        complaint = Complaint(
            reference_number=next_reference_number(now),
            resident_id=resident.id,
            title=title,
            category=category,
            description=description,
            location=location,
            status="Assigned" if department else "Submitted",
            current_department_id=department.id if department else None,
            deadline=compute_deadline(now),
        )
        db.session.add(complaint)
        try:
            db.session.commit()
            return complaint
        except IntegrityError:
            # Two complaints got the same reference number at once; try again.
            db.session.rollback()
    raise RuntimeError("Could not generate a unique reference number.")
