"""Officer workflow: progress updates, transfers and resolution."""
from datetime import datetime, timezone

from models import ComplaintUpdate, Department, Transfer, db
from services.assignment import compute_deadline

OPEN_STATUSES = ("Submitted", "Assigned", "In Progress")
STAFF_ROLES = ("officer", "admin")


class WorkflowError(Exception):
    """A business-rule violation that should be shown to the user."""


def can_manage(user, complaint):
    """Admins manage everything; officers manage their own department's complaints."""
    if not user.is_authenticated:
        return False
    if user.role == "admin":
        return True
    return (
        user.role == "officer"
        and user.department_id is not None
        and user.department_id == complaint.current_department_id
    )


def is_overdue(complaint, now=None):
    if complaint.status not in OPEN_STATUSES or complaint.deadline is None:
        return False
    now = now or datetime.now(timezone.utc)
    deadline = complaint.deadline
    if deadline.tzinfo is None:  # SQLite returns naive datetimes; we store UTC
        deadline = deadline.replace(tzinfo=timezone.utc)
    return deadline < now


def _ensure_open(complaint):
    if complaint.status not in OPEN_STATUSES:
        raise WorkflowError("This complaint is already resolved and can no longer be changed.")


def _add_update(complaint, user, message, visibility):
    db.session.add(
        ComplaintUpdate(complaint_id=complaint.id, user_id=user.id, message=message, visibility=visibility)
    )


def close_open_escalations(complaint):
    """Close active escalations once the complaint is resolved or moved on."""
    for escalation in complaint.escalations:
        if escalation.status in ("Open", "Acknowledged"):
            escalation.status = "Closed"


def add_update(complaint, user, message, visibility="Public"):
    _ensure_open(complaint)
    if visibility not in ("Public", "Internal"):
        raise WorkflowError("Invalid update visibility.")
    _add_update(complaint, user, message, visibility)
    db.session.commit()


def start_work(complaint, user):
    _ensure_open(complaint)
    if complaint.status == "In Progress":
        raise WorkflowError("Work has already started on this complaint.")
    complaint.status = "In Progress"
    _add_update(complaint, user, "Work has started on your complaint.", "Public")
    db.session.commit()


def transfer_complaint(complaint, user, to_department_id, reason):
    """Move a complaint to another department and restart its deadline."""
    _ensure_open(complaint)
    target = db.session.get(Department, to_department_id)
    if target is None:
        raise WorkflowError("Selected department does not exist.")
    if target.id == complaint.current_department_id:
        raise WorkflowError("The complaint is already with that department.")

    source = complaint.current_department
    if source is not None:
        db.session.add(
            Transfer(
                complaint_id=complaint.id,
                from_department_id=source.id,
                to_department_id=target.id,
                transferred_by=user.id,
                reason=reason,
            )
        )
        _add_update(
            complaint, user,
            f"Transferred from {source.department_name} to {target.department_name}. Reason: {reason}",
            "Internal",
        )
        public_message = f"Your complaint has been transferred to the {target.department_name}."
    else:
        _add_update(complaint, user, f"Assigned to {target.department_name}. Note: {reason}", "Internal")
        public_message = f"Your complaint has been assigned to the {target.department_name}."

    complaint.current_department_id = target.id
    complaint.status = "Assigned"
    complaint.deadline = compute_deadline()  # new department gets a fresh deadline
    close_open_escalations(complaint)
    _add_update(complaint, user, public_message, "Public")
    db.session.commit()


def resolve_complaint(complaint, user, notes, evidence_filename=None):
    _ensure_open(complaint)
    complaint.status = "Resolved"
    complaint.resolution_notes = notes
    complaint.resolution_evidence = evidence_filename
    complaint.resolved_at = datetime.now(timezone.utc)
    close_open_escalations(complaint)
    _add_update(complaint, user, "Your complaint has been resolved.", "Public")
    db.session.commit()
