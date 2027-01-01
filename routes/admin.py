from functools import wraps

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user

from forms import ActionForm
from models import Escalation, db
from services.escalation import ACTIVE_ESCALATION_STATUSES, acknowledge_escalation, escalate_overdue_complaints

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")

FILTERS = ("active", "open", "acknowledged", "closed", "all")


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated:
            return current_app.login_manager.unauthorized()
        if current_user.role != "admin":
            abort(403)
        return view(*args, **kwargs)
    return wrapped


@admin_bp.route("/escalations")
@admin_required
def escalations():
    selected = request.args.get("filter", "active")
    if selected not in FILTERS:
        selected = "active"

    all_escalations = Escalation.query.order_by(Escalation.escalated_at.desc()).all()
    counts = {
        "active": sum(e.status in ACTIVE_ESCALATION_STATUSES for e in all_escalations),
        "open": sum(e.status == "Open" for e in all_escalations),
        "acknowledged": sum(e.status == "Acknowledged" for e in all_escalations),
        "closed": sum(e.status == "Closed" for e in all_escalations),
        "all": len(all_escalations),
    }

    if selected == "active":
        items = [e for e in all_escalations if e.status in ACTIVE_ESCALATION_STATUSES]
    elif selected == "open":
        items = [e for e in all_escalations if e.status == "Open"]
    elif selected == "acknowledged":
        items = [e for e in all_escalations if e.status == "Acknowledged"]
    elif selected == "closed":
        items = [e for e in all_escalations if e.status == "Closed"]
    else:
        items = all_escalations

    return render_template(
        "admin/escalations.html",
        escalations=items,
        selected=selected,
        counts=counts,
        filters=FILTERS,
        action_form=ActionForm(),
    )


@admin_bp.route("/escalations/check", methods=["POST"])
@admin_required
def run_check():
    form = ActionForm()
    if form.validate_on_submit():
        created = escalate_overdue_complaints()
        if created:
            flash(f"Escalation check complete: {len(created)} new escalation(s) created.", "warning")
        else:
            flash("Escalation check complete: no new overdue complaints found.", "info")
    else:
        flash("Invalid request.", "danger")
    return redirect(url_for("admin.escalations"))


@admin_bp.route("/escalations/<int:escalation_id>/acknowledge", methods=["POST"])
@admin_required
def acknowledge(escalation_id):
    escalation = db.session.get(Escalation, escalation_id)
    if escalation is None:
        abort(404)
    form = ActionForm()
    if form.validate_on_submit():
        if acknowledge_escalation(escalation):
            flash("Escalation acknowledged.", "success")
        else:
            flash("Escalation is already acknowledged or closed.", "info")
    else:
        flash("Invalid request.", "danger")
    next_filter = request.args.get("filter", "active")
    if next_filter not in FILTERS:
        next_filter = "active"
    return redirect(url_for("admin.escalations", filter=next_filter))
