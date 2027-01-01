from datetime import datetime, timezone
from . import db

class Escalation(db.Model):
    __tablename__ = "escalations"
    __table_args__ = (
        db.UniqueConstraint("complaint_id", "deadline", name="uq_escalation_complaint_deadline"),
    )

    id = db.Column(db.Integer, primary_key=True)
    complaint_id = db.Column(db.Integer, db.ForeignKey("complaints.id"), nullable=False)
    deadline = db.Column(db.DateTime, nullable=False)
    escalated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    escalated_to = db.Column(db.String(100), nullable=False, default="Administrator")
    status = db.Column(db.String(50), nullable=False, default="Open")

    def __repr__(self):
        return f"<Escalation complaint={self.complaint_id} deadline={self.deadline}>"
