"""Background scheduling of the escalation check."""
import logging
import os
from datetime import datetime, timezone

from apscheduler.schedulers.background import BackgroundScheduler

from services.escalation import escalate_overdue_complaints

logger = logging.getLogger(__name__)

JOB_ID = "escalation_check"


def run_escalation_job(app):
    """Run one escalation check inside an application context."""
    with app.app_context():
        try:
            created = escalate_overdue_complaints()
            if created:
                logger.info("Escalated %d overdue complaint(s)", len(created))
            return len(created)
        except Exception:  # keep the scheduler alive whatever happens
            logger.exception("Escalation check failed")
            return 0


def build_scheduler(app):
    """Create (but do not start) a scheduler with the escalation job registered."""
    scheduler = BackgroundScheduler(timezone="UTC")
    scheduler.add_job(
        run_escalation_job,
        "interval",
        args=[app],
        minutes=app.config.get("ESCALATION_INTERVAL_MINUTES", 5),
        id=JOB_ID,
        next_run_time=datetime.now(timezone.utc),  # also run once at start-up to catch up
        max_instances=1,
        coalesce=True,
        replace_existing=True,
    )
    return scheduler


def start_scheduler(app):
    """Start the scheduler unless disabled. Returns it, or None if not started."""
    if app.testing or not app.config.get("SCHEDULER_ENABLED", True):
        return None
    scheduler = build_scheduler(app)
    scheduler.start()
    return scheduler


def is_reloader_parent(debug):
    """With Flask's debug reloader the script runs twice; only the child serves requests."""
    return debug and os.environ.get("WERKZEUG_RUN_MAIN") != "true"
