from flask_wtf import FlaskForm
from flask_wtf.file import FileAllowed, FileField
from sqlalchemy import func
from wtforms import BooleanField, PasswordField, SelectField, StringField, SubmitField, TextAreaField
from wtforms.validators import DataRequired, Email, EqualTo, Length, ValidationError

from models import Department, User, db
from services.assignment import CATEGORIES


class RegisterForm(FlaskForm):
    full_name = StringField("Full name", validators=[DataRequired(), Length(max=150)])
    email = StringField("Email", validators=[DataRequired(), Email(), Length(max=150)])
    password = PasswordField("Password", validators=[DataRequired(), Length(min=8, max=128)])
    confirm_password = PasswordField(
        "Confirm password",
        validators=[DataRequired(), EqualTo("password", message="Passwords must match.")],
    )
    submit = SubmitField("Create account")

    def validate_email(self, field):
        if User.query.filter_by(email=field.data.strip().lower()).first():
            raise ValidationError("An account with this email already exists.")


class LoginForm(FlaskForm):
    email = StringField("Email", validators=[DataRequired(), Email()])
    password = PasswordField("Password", validators=[DataRequired()])
    remember = BooleanField("Keep me signed in")
    submit = SubmitField("Log in")


class ComplaintForm(FlaskForm):
    title = StringField("Title", validators=[DataRequired(), Length(min=5, max=200)])
    category = SelectField("Category", choices=[(c, c) for c in CATEGORIES], validators=[DataRequired()])
    location = StringField("Location", validators=[DataRequired(), Length(min=3, max=255)])
    description = TextAreaField("Description", validators=[DataRequired(), Length(min=10, max=5000)])
    submit = SubmitField("Submit complaint")


class ActionForm(FlaskForm):
    """Empty form used only for CSRF protection on simple action buttons."""


class UpdateForm(FlaskForm):
    message = TextAreaField("Update", validators=[DataRequired(), Length(max=2000)])
    visibility = SelectField(
        "Visible to",
        choices=[("Public", "Resident and staff (public)"), ("Internal", "Staff only (internal)")],
        default="Public",
    )
    submit = SubmitField("Post update")


class TransferForm(FlaskForm):
    to_department = SelectField("Transfer to", coerce=int, validators=[DataRequired()])
    reason = TextAreaField("Reason for transfer", validators=[DataRequired(), Length(min=5, max=1000)])
    submit = SubmitField("Transfer complaint")


class ResolveForm(FlaskForm):
    notes = TextAreaField("Resolution notes", validators=[DataRequired(), Length(min=5, max=5000)])
    evidence = FileField(
        "Evidence (optional, PNG/JPG/PDF, max 5 MB)",
        validators=[FileAllowed(["png", "jpg", "jpeg", "pdf"], "Only PNG, JPG or PDF files are allowed.")],
    )
    submit = SubmitField("Mark as resolved")


class DepartmentForm(FlaskForm):
    department_name = StringField("Department name", validators=[DataRequired(), Length(min=2, max=100)])
    description = TextAreaField("Description", validators=[Length(max=500)])
    submit = SubmitField("Add department")

    def validate_department_name(self, field):
        existing = Department.query.filter(
            func.lower(Department.department_name) == field.data.strip().lower()
        ).first()
        if existing:
            raise ValidationError("A department with this name already exists.")


class CreateStaffForm(FlaskForm):
    full_name = StringField("Full name", validators=[DataRequired(), Length(max=150)])
    email = StringField("Email", validators=[DataRequired(), Email(), Length(max=150)])
    password = PasswordField("Password", validators=[DataRequired(), Length(min=8, max=128)])
    role = SelectField(
        "Role",
        choices=[("officer", "Department officer"), ("admin", "Administrator")],
        validators=[DataRequired()],
    )
    department_id = SelectField("Department", coerce=int, default=0)
    submit = SubmitField("Create account")

    def validate_email(self, field):
        if User.query.filter_by(email=field.data.strip().lower()).first():
            raise ValidationError("An account with this email already exists.")

    def validate_department_id(self, field):
        if self.role.data == "officer" and (
            not field.data or db.session.get(Department, field.data) is None
        ):
            raise ValidationError("Officers must be assigned to a department.")
