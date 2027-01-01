from datetime import datetime, timezone
from . import db

class Transfer(db.Model):
    __tablename__ = "transfers"

    id = db.Column(db.Integer, primary_key=True)
    complaint_id = db.Column(db.Integer, db.ForeignKey("complaints.id"), nullable=False)
    from_department_id = db.Column(db.Integer, db.ForeignKey("departments.id"), nullable=False)
    to_department_id = db.Column(db.Integer, db.ForeignKey("departments.id"), nullable=False)
    transferred_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    reason = db.Column(db.Text, nullable=False)
    transferred_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    from_department = db.relationship("Department", foreign_keys=[from_department_id])
    to_department = db.relationship("Department", foreign_keys=[to_department_id])
    officer = db.relationship("User", foreign_keys=[transferred_by])

    def __repr__(self):
        return f"<Transfer {self.complaint_id}: {self.from_department_id} -> {self.to_department_id}>"
