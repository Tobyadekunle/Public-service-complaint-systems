from . import db

class Department(db.Model):
    __tablename__ = "departments"

    id = db.Column(db.Integer, primary_key=True)
    department_name = db.Column(db.String(100), nullable=False, unique=True)
    description = db.Column(db.Text, nullable=True)

    users = db.relationship("User", backref="department", lazy=True)
    complaints = db.relationship("Complaint", backref="current_department", lazy=True)

    def __repr__(self):
        return f"<Department {self.department_name}>"
