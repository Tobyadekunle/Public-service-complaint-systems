from functools import wraps

from flask import Blueprint, Response, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user

from forms import ActionForm, CreateStaffForm, DepartmentForm
from models import Department, Escalation, User, db
from services.escalation import ACTIVE_ESCALATION_STATUSES, acknowledge_escalation, escalate_overdue_complaints
from services.reporting import build_summary, export_complaints_csv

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


@admin_bp.route("/reports")
@admin_required
def reports():
    return render_template("admin/reports.html", summary=build_summary())


@admin_bp.route("/reports/export.csv")
@admin_required
def export_csv():
    return Response(
        export_complaints_csv(),
        mimetype="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="complaints-report.csv"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@admin_bp.route("/departments", methods=["GET", "POST"])
@admin_required
def departments():
    form = DepartmentForm()
    if form.validate_on_submit():
        department = Department(
            department_name=form.department_name.data.strip(),
            description=(form.description.data or "").strip() or None,
        )
        db.session.add(department)
        db.session.commit()
        flash("Department created.", "success")
        return redirect(url_for("admin.departments"))
    all_departments = Department.query.order_by(Department.department_name).all()
    return render_template("admin/departments.html", departments=all_departments, form=form)


@admin_bp.route("/users", methods=["GET", "POST"])
@admin_required
def users():
    form = CreateStaffForm()
    all_departments = Department.query.order_by(Department.department_name).all()
    form.department_id.choices = [(0, "— None (admin only) —")] + [
        (d.id, d.department_name) for d in all_departments
    ]
    if form.validate_on_submit():
        user = User(
            full_name=form.full_name.data.strip(),
            email=form.email.data.strip().lower(),
            role=form.role.data,
            department_id=form.department_id.data if form.role.data == "officer" else None,
        )
        user.set_password(form.password.data)
        db.session.add(user)
        db.session.commit()
        flash(f"Account created for {user.email}.", "success")
        return redirect(url_for("admin.users"))
    all_users = User.query.order_by(User.role, User.full_name).all()
    return render_template("admin/users.html", users=all_users, form=form)
