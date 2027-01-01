from functools import wraps

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user

from forms import ActionForm, ResolveForm, TransferForm, UpdateForm
from models import Complaint, Department, db
from services import workflow
from services.evidence import save_evidence
from services.workflow import STAFF_ROLES, WorkflowError

officer_bp = Blueprint("officer", __name__, url_prefix="/officer")

FILTERS = ("open", "overdue", "resolved", "all")


def staff_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated:
            return current_app.login_manager.unauthorized()
        if current_user.role not in STAFF_ROLES:
            abort(403)
        return view(*args, **kwargs)
    return wrapped


def _load_managed(complaint_id):
    complaint = db.session.get(Complaint, complaint_id)
    # 404 (not 403) so staff can't probe other departments' complaints.
    if complaint is None or not workflow.can_manage(current_user, complaint):
        abort(404)
    return complaint


def _flash_errors(form):
    for errors in form.errors.values():
        for error in errors:
            flash(error, "danger")


def _back(complaint):
    return redirect(url_for("officer.complaint_detail", complaint_id=complaint.id))


@officer_bp.route("/dashboard")
@staff_required
def dashboard():
    selected = request.args.get("filter", "open")
    if selected not in FILTERS:
        selected = "open"

    query = Complaint.query
    if current_user.role == "officer":
        query = query.filter(Complaint.current_department_id == current_user.department_id)
    complaints = query.order_by(Complaint.deadline.asc()).all()

    counts = {
        "open": sum(c.status in workflow.OPEN_STATUSES for c in complaints),
        "overdue": sum(workflow.is_overdue(c) for c in complaints),
        "resolved": sum(c.status == "Resolved" for c in complaints),
        "all": len(complaints),
    }
    if selected == "open":
        complaints = [c for c in complaints if c.status in workflow.OPEN_STATUSES]
    elif selected == "overdue":
        complaints = [c for c in complaints if workflow.is_overdue(c)]
    elif selected == "resolved":
        complaints = [c for c in complaints if c.status == "Resolved"]

    return render_template(
        "officer/dashboard.html", complaints=complaints, selected=selected, counts=counts, filters=FILTERS
    )


@officer_bp.route("/complaints/<int:complaint_id>")
@staff_required
def complaint_detail(complaint_id):
    complaint = _load_managed(complaint_id)

    transfer_form = TransferForm()
    transfer_form.to_department.choices = [
        (d.id, d.department_name)
        for d in Department.query.order_by(Department.department_name).all()
        if d.id != complaint.current_department_id
    ]
    return render_template(
        "officer/complaint_detail.html",
        complaint=complaint,
        update_form=UpdateForm(),
        transfer_form=transfer_form,
        resolve_form=ResolveForm(),
        action_form=ActionForm(),
        overdue=workflow.is_overdue(complaint),
    )


@officer_bp.route("/complaints/<int:complaint_id>/start", methods=["POST"])
@staff_required
def start(complaint_id):
    complaint = _load_managed(complaint_id)
    form = ActionForm()
    if form.validate_on_submit():
        try:
            workflow.start_work(complaint, current_user)
            flash("Complaint marked as In Progress.", "success")
        except WorkflowError as exc:
            flash(str(exc), "danger")
    else:
        _flash_errors(form)
    return _back(complaint)


@officer_bp.route("/complaints/<int:complaint_id>/update", methods=["POST"])
@staff_required
def post_update(complaint_id):
    complaint = _load_managed(complaint_id)
    form = UpdateForm()
    if form.validate_on_submit():
        try:
            workflow.add_update(complaint, current_user, form.message.data.strip(), form.visibility.data)
            flash("Update posted.", "success")
        except WorkflowError as exc:
            flash(str(exc), "danger")
    else:
        _flash_errors(form)
    return _back(complaint)


@officer_bp.route("/complaints/<int:complaint_id>/transfer", methods=["POST"])
@staff_required
def transfer(complaint_id):
    complaint = _load_managed(complaint_id)
    form = TransferForm()
    form.to_department.choices = [(d.id, d.department_name) for d in Department.query.all()]
    if form.validate_on_submit():
        try:
            workflow.transfer_complaint(
                complaint, current_user, form.to_department.data, form.reason.data.strip()
            )
            flash("Complaint transferred.", "success")
            # The officer may no longer manage this complaint after transferring it.
            if not workflow.can_manage(current_user, complaint):
                return redirect(url_for("officer.dashboard"))
        except WorkflowError as exc:
            flash(str(exc), "danger")
    else:
        _flash_errors(form)
    return _back(complaint)


@officer_bp.route("/complaints/<int:complaint_id>/resolve", methods=["POST"])
@staff_required
def resolve(complaint_id):
    complaint = _load_managed(complaint_id)
    form = ResolveForm()
    if form.validate_on_submit():
        try:
            if complaint.status not in workflow.OPEN_STATUSES:
                raise WorkflowError("This complaint is already resolved and can no longer be changed.")
            filename = None
            upload = form.evidence.data
            if upload and upload.filename:
                filename = save_evidence(upload, current_app.config["UPLOAD_FOLDER"])
            workflow.resolve_complaint(complaint, current_user, form.notes.data.strip(), filename)
            flash("Complaint marked as resolved.", "success")
        except WorkflowError as exc:
            flash(str(exc), "danger")
    else:
        _flash_errors(form)
    return _back(complaint)
