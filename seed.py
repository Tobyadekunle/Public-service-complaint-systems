from app import create_app
from models import db, Department, User

app = create_app()

DEPARTMENTS = [
    ("Works Department", "Road damage, bridge damage"),
    ("Electrical Department", "Streetlight or public lighting faults"),
    ("Environmental Department", "Blocked drainage, waste-related issues"),
    ("Water Department", "Public water supply and pipeline problems"),
    ("Maintenance Department", "Public building and facility damage"),
]

TEST_USERS = [
    ("Resident One", "resident1@example.com", "Password123!", "resident", None),
    ("Works Officer", "officer1@example.com", "Password123!", "officer", "Works Department"),
    ("Water Officer", "officer2@example.com", "Password123!", "officer", "Water Department"),
    ("Maintenance Officer", "officer3@example.com", "Password123!", "officer", "Maintenance Department"),
    ("System Admin", "admin@example.com", "AdminPass123!", "admin", None),
]

with app.app_context():
    db.create_all()

    dept_map = {}
    for name, desc in DEPARTMENTS:
        dept = Department.query.filter_by(department_name=name).first()
        if not dept:
            dept = Department(department_name=name, description=desc)
            db.session.add(dept)
            db.session.flush()
        dept_map[name] = dept.id

    for full_name, email, password, role, dept_name in TEST_USERS:
        if not User.query.filter_by(email=email).first():
            user = User(
                full_name=full_name,
                email=email,
                role=role,
                department_id=dept_map.get(dept_name),
            )
            user.set_password(password)
            db.session.add(user)

    db.session.commit()
    print("Seed complete: 5 departments and 5 test accounts ready.")
