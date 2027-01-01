from datetime import datetime, timezone
from . import db

class Complaint(db.Model):
    __tablename__ = "complaints"

    id = db.Column(db.Integer, primary_key=True)
    reference_number = db.Column(db.String(30), nullable=False, unique=True)  # e.g., PSC-2027-0001
    resident_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    category = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text, nullable=False)
    location = db.Column(db.String(255), nullable=False)
    status = db.Column(db.String(50), nullable=False, default="Submitted")
    current_department_id = db.Column(db.Integer, db.ForeignKey("departments.id"), nullable=True)
    deadline = db.Column(db.DateTime, nullable=True)
    resolution_notes = db.Column(db.Text, nullable=True)
    resolution_evidence = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    resolved_at = db.Column(db.DateTime, nullable=True)

    transfers = db.relationship("Transfer", backref="complaint", lazy=True, order_by="Transfer.transferred_at")
    escalations = db.relationship("Escalation", backref="complaint", lazy=True)
    updates = db.relationship("ComplaintUpdate", backref="complaint", lazy=True, order_by="ComplaintUpdate.created_at")

    def __repr__(self):
        return f"<Complaint {self.reference_number}>"
