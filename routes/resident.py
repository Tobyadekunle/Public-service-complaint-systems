from functools import wraps

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import func

from forms import ComplaintForm
from models import Complaint, db
from services.assignment import create_complaint

resident_bp = Blueprint("resident", __name__, url_prefix="/resident")


def resident_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated:
            return current_app.login_manager.unauthorized()
        if current_user.role != "resident":
            abort(403)
        return view(*args, **kwargs)
    return wrapped


@resident_bp.route("/dashboard")
@resident_required
def dashboard():
    complaints = (
        Complaint.query.filter_by(resident_id=current_user.id)
        .order_by(Complaint.created_at.desc())
        .all()
    )
    return render_template("resident/dashboard.html", complaints=complaints)


@resident_bp.route("/complaints/new", methods=["GET", "POST"])
@resident_required
def new_complaint():
    form = ComplaintForm()
    if form.validate_on_submit():
        complaint = create_complaint(
            resident=current_user,
            title=form.title.data.strip(),
            category=form.category.data,
            description=form.description.data.strip(),
            location=form.location.data.strip(),
        )
        flash(f"Complaint submitted. Your reference number is {complaint.reference_number}.", "success")
        return redirect(url_for("resident.complaint_detail", complaint_id=complaint.id))
    return render_template("resident/new_complaint.html", form=form)


@resident_bp.route("/complaints/<int:complaint_id>")
@resident_required
def complaint_detail(complaint_id):
    complaint = db.session.get(Complaint, complaint_id)
    # Residents may only see their own complaints; 404 avoids revealing others exist.
    if complaint is None or complaint.resident_id != current_user.id:
        abort(404)
    public_updates = [u for u in complaint.updates if u.visibility == "Public"]
    return render_template(
        "resident/complaint_detail.html", complaint=complaint, updates=public_updates
    )


@resident_bp.route("/track")
@resident_required
def track():
    ref = request.args.get("ref", "").strip()
    if ref:
        # Restrict lookup to the signed-in resident so others' references aren't leaked.
        complaint = Complaint.query.filter(
            func.upper(Complaint.reference_number) == ref.upper(),
            Complaint.resident_id == current_user.id,
        ).first()
        if complaint is not None:
            return redirect(url_for("resident.complaint_detail", complaint_id=complaint.id))
        return render_template("resident/track.html", ref=ref, not_found=True)
    return render_template("resident/track.html", ref="", not_found=False)
