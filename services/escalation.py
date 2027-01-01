"""Deadline escalation: flag overdue complaints to the administrator."""
from datetime import datetime, timezone

from sqlalchemy.exc import IntegrityError

from models import Complaint, Escalation, db
from services.workflow import OPEN_STATUSES

ACTIVE_ESCALATION_STATUSES = ("Open", "Acknowledged")


def escalate_overdue_complaints(now=None):
    """Create one escalation for every open complaint that is past its deadline.

    Safe to run repeatedly: a complaint is escalated at most once per deadline
    (enforced by a unique constraint), so a transfer that resets the deadline
    can escalate again later if the new deadline is also missed.
    Returns the list of escalations created by this run.
    """
    now = now or datetime.now(timezone.utc)
    cutoff = now.astimezone(timezone.utc).replace(tzinfo=None)  # DB stores naive UTC

    overdue = Complaint.query.filter(
        Complaint.status.in_(OPEN_STATUSES),
        Complaint.deadline.isnot(None),
        Complaint.deadline < cutoff,
    ).all()

    created = []
    for complaint in overdue:
        already = Escalation.query.filter_by(
            complaint_id=complaint.id, deadline=complaint.deadline
        ).first()
        if already:
            continue
        escalation = Escalation(complaint_id=complaint.id, deadline=complaint.deadline)
        db.session.add(escalation)
        try:
            db.session.commit()
            created.append(escalation)
        except IntegrityError:
            db.session.rollback()  # another process escalated it first
    return created


def acknowledge_escalation(escalation):
    if escalation.status != "Open":
        return False
    escalation.status = "Acknowledged"
    db.session.commit()
    return True
