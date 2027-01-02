import csv
import io
import unittest
from datetime import datetime, timedelta, timezone

from models import Complaint, Department, Escalation, Transfer, User, db
from services.assignment import create_complaint
from services.escalation import escalate_overdue_complaints
from services.scheduler import JOB_ID, build_scheduler
from tests.test_day3 import OfficerTestCase


class ReportingTests(OfficerTestCase):
    def test_admin_reports_page_metrics(self):
        water = Department.query.filter_by(department_name="Water Department").first()
        # Make road overdue and escalated.
        self.road.deadline = datetime.now(timezone.utc) - timedelta(hours=2)
        db.session.commit()
        escalate_overdue_complaints()

        # Transfer a new complaint once to record a transfer.
        moved = create_complaint(
            self.resident, "Broken bridge", "Bridge damage", "Cracked bridge deck", "River Rd"
        )
        self.login("officer1@example.com")
        self.post(
            f"/officer/complaints/{moved.id}/transfer",
            to_department=water.id,
            reason="Water pipe under bridge",
        )
        self.client.post("/logout")

        # Resolve pipe with an explicit 4-hour duration.
        self.pipe.created_at = datetime.now(timezone.utc) - timedelta(hours=4)
        self.pipe.status = "Resolved"
        self.pipe.resolved_at = self.pipe.created_at + timedelta(hours=4)
        db.session.commit()

        self.login("admin@example.com", "AdminPass123!")
        resp = self.client.get("/admin/reports")
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Reports &amp; Analytics", resp.data)
        self.assertIn(b"Works Department", resp.data)
        self.assertIn(b"Water Department", resp.data)
        self.assertIn(b"Road damage", resp.data)
        self.assertIn(b"Bridge damage", resp.data)
        self.assertIn(b"4.0 hrs", resp.data)

    def test_admin_routes_access_control(self):
        routes = (
            "/admin/reports",
            "/admin/reports/export.csv",
            "/admin/departments",
            "/admin/users",
        )
        for path in routes:
            self.assertEqual(self.client.get(path).status_code, 302, path)

        self.login("resident1@example.com")
        for path in routes:
            self.assertEqual(self.client.get(path).status_code, 403, path)
        self.client.post("/logout")

        self.login("officer1@example.com")
        for path in routes:
            self.assertEqual(self.client.get(path).status_code, 403, path)

    def test_csv_export_and_formula_neutralization(self):
        create_complaint(
            self.resident, "=SUM(A1:A2)", "Road damage", "Formula injection test", "Test Ave"
        )
        self.login("admin@example.com", "AdminPass123!")
        resp = self.client.get("/admin/reports/export.csv")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("text/csv", resp.content_type)
        self.assertIn("complaints-report.csv", resp.headers.get("Content-Disposition", ""))
        self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")

        rows = list(csv.reader(io.StringIO(resp.get_data(as_text=True))))
        self.assertEqual(rows[0][0], "Reference")
        titles = [row[1] for row in rows[1:]]
        self.assertIn("'=SUM(A1:A2)", titles)
        self.assertEqual(len(rows) - 1, Complaint.query.count())


class AdminManagementTests(OfficerTestCase):
    def test_create_department_and_reject_duplicate(self):
        self.login("admin@example.com", "AdminPass123!")
        resp = self.client.post(
            "/admin/departments",
            data={"department_name": "Sanitation Department", "description": "Public sanitation"},
            follow_redirects=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Department created.", resp.data)
        self.assertIsNotNone(Department.query.filter_by(department_name="Sanitation Department").first())

        dup = self.client.post(
            "/admin/departments",
            data={"department_name": "sanitation department", "description": "Duplicate"},
        )
        self.assertEqual(dup.status_code, 200)
        self.assertIn(b"already exists", dup.data)

    def test_create_officer_and_admin_accounts(self):
        elec = Department.query.filter_by(department_name="Electrical Department").first()
        self.login("admin@example.com", "AdminPass123!")

        # Officer without a department is rejected.
        bad = self.client.post(
            "/admin/users",
            data={
                "full_name": "No Dept",
                "email": "nodept@example.com",
                "password": "Password123!",
                "role": "officer",
                "department_id": "0",
            },
        )
        self.assertEqual(bad.status_code, 200)
        self.assertIn(b"Officers must be assigned to a department.", bad.data)
        self.assertIsNone(User.query.filter_by(email="nodept@example.com").first())

        # Valid officer is created and can log in to their own department dashboard.
        resp = self.client.post(
            "/admin/users",
            data={
                "full_name": "Electrical Officer",
                "email": "elec@example.com",
                "password": "Password123!",
                "role": "officer",
                "department_id": str(elec.id),
            },
            follow_redirects=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Account created for elec@example.com.", resp.data)
        elec_user = User.query.filter_by(email="elec@example.com").first()
        self.assertEqual(elec_user.role, "officer")
        self.assertEqual(elec_user.department_id, elec.id)

        # Duplicate email is rejected.
        dup = self.client.post(
            "/admin/users",
            data={
                "full_name": "Dup Officer",
                "email": "elec@example.com",
                "password": "Password123!",
                "role": "officer",
                "department_id": str(elec.id),
            },
        )
        self.assertEqual(dup.status_code, 200)
        self.assertIn(b"already exists", dup.data)

        # Admin account has department_id=None even if a department was selected.
        admin_resp = self.client.post(
            "/admin/users",
            data={
                "full_name": "Second Admin",
                "email": "admin2@example.com",
                "password": "Password123!",
                "role": "admin",
                "department_id": str(elec.id),
            },
            follow_redirects=True,
        )
        self.assertEqual(admin_resp.status_code, 200)
        second_admin = User.query.filter_by(email="admin2@example.com").first()
        self.assertEqual(second_admin.role, "admin")
        self.assertIsNone(second_admin.department_id)

        # Verify newly created officer can log in and view dashboard.
        self.client.post("/logout")
        login_resp = self.login("elec@example.com", "Password123!")
        self.assertEqual(login_resp.status_code, 302)
        dash = self.client.get("/officer/dashboard")
        self.assertEqual(dash.status_code, 200)
        self.assertIn(b"Electrical Department complaints", dash.data)


class ResidentTrackingTests(OfficerTestCase):
    def test_track_own_complaint_by_reference(self):
        self.login("resident1@example.com")
        for ref in (self.road.reference_number.lower(), self.road.reference_number.upper()):
            resp = self.client.get(f"/resident/track?ref={ref}")
            self.assertEqual(resp.status_code, 302)
            self.assertTrue(resp.headers["Location"].endswith(f"/resident/complaints/{self.road.id}"))

    def test_track_unknown_or_other_residents_reference_not_found(self):
        self.login("resident1@example.com")
        unknown = self.client.get("/resident/track?ref=PSC-9999-9999")
        self.assertEqual(unknown.status_code, 200)
        self.assertIn(b"No complaint found", unknown.data)
        self.client.post("/logout")

        self.login("resident2@example.com")
        other = self.client.get(f"/resident/track?ref={self.road.reference_number}")
        self.assertEqual(other.status_code, 200)
        self.assertIn(b"No complaint found", other.data)
        self.assertNotIn(self.road.title.encode(), other.data)

    def test_officer_forbidden_from_track(self):
        self.login("officer1@example.com")
        self.assertEqual(self.client.get("/resident/track").status_code, 403)


class MandatoryEndToEndTests(OfficerTestCase):
    def test_a_double_transfer_owner_history_and_privacy(self):
        water = Department.query.filter_by(department_name="Water Department").first()
        maint = Department.query.filter_by(department_name="Maintenance Department").first()
        self.add_user("Maintenance Officer", "officer3@example.com", "Password123!", "officer", maint.id)
        db.session.commit()

        # 1. Resident submits a Road damage complaint (routed to Works).
        self.login("resident1@example.com")
        self.submit(category="Road damage", title="Sinking manhole cover")
        complaint = Complaint.query.filter_by(title="Sinking manhole cover").one()
        ref = complaint.reference_number
        self.client.post("/logout")

        # 2. Works officer transfers to Water with internal reason 1.
        self.login("officer1@example.com")
        self.post(
            f"/officer/complaints/{complaint.id}/transfer",
            to_department=water.id,
            reason="Internal reason one: sewer line",
        )
        self.client.post("/logout")

        # 3. Water officer transfers to Maintenance with internal reason 2.
        self.login("officer2@example.com")
        self.post(
            f"/officer/complaints/{complaint.id}/transfer",
            to_department=maint.id,
            reason="Internal reason two: facility cover",
        )
        self.client.post("/logout")

        # 4. Admin verifies Maintenance is current owner and both transfers/reasons exist.
        self.login("admin@example.com", "AdminPass123!")
        admin_detail = self.client.get(f"/officer/complaints/{complaint.id}")
        self.assertEqual(admin_detail.status_code, 200)
        self.assertIn(b"Maintenance Department", admin_detail.data)
        self.assertIn(b"Internal reason one: sewer line", admin_detail.data)
        self.assertIn(b"Internal reason two: facility cover", admin_detail.data)
        self.assertEqual(Transfer.query.filter_by(complaint_id=complaint.id).count(), 2)
        self.client.post("/logout")

        # 5. Resident tracks by reference: sees Maintenance and public updates, not reasons.
        self.login("resident1@example.com")
        tracked = self.client.get(f"/resident/track?ref={ref}", follow_redirects=True)
        self.assertEqual(tracked.status_code, 200)
        self.assertIn(b"Maintenance Department", tracked.data)
        self.assertIn(b"transferred to the Water Department", tracked.data)
        self.assertIn(b"transferred to the Maintenance Department", tracked.data)
        self.assertNotIn(b"Internal reason one", tracked.data)
        self.assertNotIn(b"Internal reason two", tracked.data)

    def test_b_controlled_clock_escalation_idempotent(self):
        # Keep the sibling fixture complaint beyond the simulated clock so only road escalates.
        self.pipe.deadline = self.road.deadline.replace(tzinfo=timezone.utc) + timedelta(hours=24)
        db.session.commit()
        future_clock = self.road.deadline.replace(tzinfo=timezone.utc) + timedelta(hours=1)
        first = escalate_overdue_complaints(now=future_clock)
        self.assertEqual(len(first), 1)
        self.assertEqual(first[0].complaint_id, self.road.id)

        second = escalate_overdue_complaints(now=future_clock)
        self.assertEqual(second, [])
        self.assertEqual(Escalation.query.filter_by(complaint_id=self.road.id).count(), 1)


class SchedulerTimezoneTests(OfficerTestCase):
    def test_scheduler_next_run_time_is_timezone_aware(self):
        scheduler = build_scheduler(self.app)
        job = scheduler.get_job(JOB_ID)
        self.assertIsNotNone(job)
        self.assertIsNotNone(job.next_run_time.tzinfo)


if __name__ == "__main__":
    unittest.main()
