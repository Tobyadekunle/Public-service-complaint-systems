from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()

# Import models so SQLAlchemy registers them before db.create_all()
from .department import Department
from .user import User
from .complaint import Complaint
from .transfer import Transfer
from .escalation import Escalation
from .update import ComplaintUpdate
