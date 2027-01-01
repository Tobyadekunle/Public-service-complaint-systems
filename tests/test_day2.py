import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from app import create_app
from config import Config
from models import Complaint, ComplaintUpdate, Department, User, db
from services.assignment import CATEGORY_DEPARTMENT, get_department_for_category


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    WTF_CSRF_ENABLED = False
    UPLOAD_FOLDER = tempfile.mkdtemp()


class BaseTestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app(TestConfig)
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()

        for name in sorted(set(CATEGORY_DEPARTMENT.values())):
            db.session.add(Department(department_name=name))
        db.session.flush()
        works = Department.query.filter_by(department_name="Works Department").first()
        self.add_user("Resident One", "resident1@example.com", "Password123!", "resident")
        self.add_user("Resident Two", "resident2@example.com", "Password123!", "resident")
        self.add_user("Works Officer", "officer1@example.com", "Password123!", "officer", works.id)
        db.session.commit()
        self.client = self.app.test_client()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    @staticmethod
    def add_user(name, email, password, role, department_id=None):
        user = User(full_name=name, email=email, role=role, department_id=department_id)
        user.set_password(password)
        db.session.add(user)
        return user

    def login(self, email="resident1@example.com", password="Password123!"):
        return self.client.post("/login", data={"email": email, "password": password})

    def submit(self, category="Road damage", title="Large pothole"):
        return self.client.post(
            "/resident/complaints/new",
            data={
                "title": title,
                "category": category,
                "location": "Main Street",
                "description": "There is a very large pothole here.",
            },
        )


class AuthTests(BaseTestCase):
    def test_register_creates_resident(self):
        resp = self.client.post("/register", data={
            "full_name": "New Person", "email": "New@Example.com",
            "password": "LongPassword1", "confirm_password": "LongPassword1",
        })
        self.assertEqual(resp.status_code, 302)
        user = User.query.filter_by(email="new@example.com").first()
        self.assertIsNotNone(user)
        self.assertEqual(user.role, "resident")
        self.assertNotEqual(user.password_hash, "LongPassword1")

    def test_register_cannot_choose_role(self):
        self.client.post("/register", data={
            "full_name": "Sneaky", "email": "sneaky@example.com", "role": "admin",
            "password": "LongPassword1", "confirm_password": "LongPassword1",
        })
        self.assertEqual(User.query.filter_by(email="sneaky@example.com").first().role, "resident")

    def test_register_rejects_duplicate_email(self):
        resp = self.client.post("/register", data={
            "full_name": "Dup", "email": "resident1@example.com",
            "password": "LongPassword1", "confirm_password": "LongPassword1",
        })
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"already exists", resp.data)
        self.assertEqual(User.query.filter_by(email="resident1@example.com").count(), 1)

    def test_register_rejects_short_password(self):
        resp = self.client.post("/register", data={
            "full_name": "Short", "email": "short@example.com",
            "password": "abc", "confirm_password": "abc",
        })
        self.assertEqual(resp.status_code, 200)
        self.assertIsNone(User.query.filter_by(email="short@example.com").first())

    def test_login_success_and_wrong_password(self):
        self.assertEqual(self.login().status_code, 302)
        self.client.post("/logout")
        resp = self.login(password="wrong")
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Invalid email or password", resp.data)

    def test_login_blocks_open_redirect(self):
        resp = self.client.post("/login?next=https://evil.example.com",
                                data={"email": "resident1@example.com", "password": "Password123!"})
        self.assertNotIn("evil.example.com", resp.headers["Location"])
        resp = self.client.post("/logout")
        resp = self.client.post("/login?next=//evil.example.com",
                                data={"email": "resident1@example.com", "password": "Password123!"})
        self.assertNotIn("evil.example.com", resp.headers["Location"])

    def test_dashboard_requires_login(self):
        resp = self.client.get("/resident/dashboard")
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/login", resp.headers["Location"])


class RoutingTests(BaseTestCase):
    def test_every_category_maps_to_a_seeded_department(self):
        for category, dept_name in CATEGORY_DEPARTMENT.items():
            dept = get_department_for_category(category)
            self.assertIsNotNone(dept, category)
            self.assertEqual(dept.department_name, dept_name)

    def test_submit_routes_and_sets_deadline(self):
        self.login()
        resp = self.submit("Streetlight or public lighting fault")
        self.assertEqual(resp.status_code, 302)
        c = Complaint.query.one()
        self.assertEqual(c.current_department.department_name, "Electrical Department")
        self.assertEqual(c.status, "Assigned")
        self.assertRegex(c.reference_number, r"^PSC-\d{4}-0001$")
        deadline = c.deadline.replace(tzinfo=timezone.utc)
        self.assertAlmostEqual(
            (deadline - datetime.now(timezone.utc)).total_seconds(),
            timedelta(hours=72).total_seconds(), delta=60,
        )

    def test_reference_numbers_increment(self):
        self.login()
        self.submit()
        self.submit(title="Another pothole")
        refs = sorted(c.reference_number for c in Complaint.query.all())
        self.assertTrue(refs[0].endswith("-0001"))
        self.assertTrue(refs[1].endswith("-0002"))

    def test_invalid_category_rejected(self):
        self.login()
        resp = self.submit(category="Not a category")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(Complaint.query.count(), 0)

    def test_complaint_without_seeded_department_stays_submitted(self):
        Department.query.filter_by(department_name="Works Department").update({"department_name": "Renamed"})
        db.session.commit()
        self.login()
        self.submit("Road damage")
        c = Complaint.query.one()
        self.assertEqual(c.status, "Submitted")
        self.assertIsNone(c.current_department_id)


class AccessControlTests(BaseTestCase):
    def test_resident_cannot_view_other_residents_complaint(self):
        self.login()
        self.submit()
        complaint_id = Complaint.query.one().id
        self.client.post("/logout")
        self.login("resident2@example.com")
        self.assertEqual(self.client.get(f"/resident/complaints/{complaint_id}").status_code, 404)

    def test_resident_sees_own_complaint_and_only_public_updates(self):
        self.login()
        self.submit()
        c = Complaint.query.one()
        officer = User.query.filter_by(role="officer").first()
        db.session.add_all([
            ComplaintUpdate(complaint_id=c.id, user_id=officer.id, message="Crew dispatched", visibility="Public"),
            ComplaintUpdate(complaint_id=c.id, user_id=officer.id, message="Budget is tight", visibility="Internal"),
        ])
        db.session.commit()
        resp = self.client.get(f"/resident/complaints/{c.id}")
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Crew dispatched", resp.data)
        self.assertNotIn(b"Budget is tight", resp.data)

    def test_officer_cannot_use_resident_pages(self):
        self.login("officer1@example.com")
        self.assertEqual(self.client.get("/resident/complaints/new").status_code, 403)


if __name__ == "__main__":
    unittest.main()
