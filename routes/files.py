from flask import Blueprint, abort, current_app, send_from_directory
from flask_login import current_user, login_required

from models import Complaint
from services import workflow

files_bp = Blueprint("files", __name__)


@files_bp.route("/evidence/<path:filename>")
@login_required
def evidence(filename):
    """Serve resolution evidence only to the complaint's resident or managing staff."""
    complaint = Complaint.query.filter_by(resolution_evidence=filename).first()
    if complaint is None:
        abort(404)
    is_owner = current_user.id == complaint.resident_id
    if not (is_owner or workflow.can_manage(current_user, complaint)):
        abort(404)
    response = send_from_directory(current_app.config["UPLOAD_FOLDER"], filename)
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response
