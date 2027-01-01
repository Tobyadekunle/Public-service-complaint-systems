import unittest
from datetime import datetime, timedelta, timezone

from models import Complaint, Department, Escalation, User, db
from services.assignment import create_complaint
from services.escalation import escalate_overdue_complaints
from services.scheduler import JOB_ID, build_scheduler, run_escalation_job, start_scheduler
from tests.test_day3 import OfficerTestCase


class EscalationServiceTests(OfficerTestCase):
    def _make_overdue(self, complaint, hours_ago=2):
        complaint.deadline = datetime.now(timezone.utc) - timedelta(hours=hours_ago)
        db.session.commit()

    def test_overdue_open_complaint_is_escalated_once(self):
        self._make_overdue(self.road)
        first = escalate_overdue_complaints()
        self.assertEqual(len(first), 1)
        self.assertEqual(first[0].complaint_id, self.road.id)
        self.assertEqual(first[0].status, "Open")
        self.assertEqual(first[0].escalated_to, "Administrator")

        # Repeated runs must not duplicate escalations for the same deadline.
        second = escalate_overdue_complaints()
        self.assertEqual(second, [])
        self.assertEqual(Escalation.query.count(), 1)

    def test_not_overdue_and_resolved_complaints_not_escalated(self):
        self._make_overdue(self.pipe)
        self.pipe.status = "Resolved"
        db.session.commit()

        created = escalate_overdue_complaints()
        self.assertEqual(created, [])
        self.assertEqual(Escalation.query.count(), 0)

    def test_resolving_closes_active_escalations(self):
        self._make_overdue(self.road)
        escalate_overdue_complaints()
        self.login("officer1@example.com")
        self.resolve(self.road.id)
        db.session.expire_all()
        esc = Escalation.query.one()
        self.assertEqual(esc.status, "Closed")

    def test_transfer_closes_old_escalation_and_allows_new_escalation_for_new_deadline(self):
        self._make_overdue(self.road)
        escalate_overdue_complaints()
        water = Department.query.filter_by(department_name="Water Department").first()

        self.login("officer1@example.com")
        self.post(f"/officer/complaints/{self.road.id}/transfer",
                  to_department=water.id, reason="Needs water team")
        db.session.expire_all()
        old_esc = Escalation.query.one()
        self.assertEqual(old_esc.status, "Closed")

        # If the new department also misses the fresh deadline, a second escalation is created.
        c = db.session.get(Complaint, self.road.id)
        self._make_overdue(c, hours_ago=1)
        created = escalate_overdue_complaints()
        self.assertEqual(len(created), 1)
        self.assertEqual(Escalation.query.count(), 2)


class SchedulerTests(OfficerTestCase):
    def test_start_scheduler_disabled_in_testing(self):
        self.assertIsNone(start_scheduler(self.app))

    def test_build_scheduler_registers_job_and_job_runs(self):
        scheduler = build_scheduler(self.app)
        job = scheduler.get_job(JOB_ID)
        self.assertIsNotNone(job)

        self.road.deadline = datetime.now(timezone.utc) - timedelta(hours=3)
        db.session.commit()
        count = run_escalation_job(self.app)
        self.assertEqual(count, 1)
        self.assertEqual(Escalation.query.count(), 1)


class AdminEscalationRouteTests(OfficerTestCase):
    def test_access_control_on_admin_escalations(self):
        self.assertEqual(self.client.get("/admin/escalations").status_code, 302)

        self.login("resident1@example.com")
        self.assertEqual(self.client.get("/admin/escalations").status_code, 403)
        self.assertEqual(self.post("/admin/escalations/check").status_code, 403)
        self.client.post("/logout")

        self.login("officer1@example.com")
        self.assertEqual(self.client.get("/admin/escalations").status_code, 403)
        self.assertEqual(self.post("/admin/escalations/check").status_code, 403)

    def test_admin_can_run_check_view_and_acknowledge(self):
        self.road.deadline = datetime.now(timezone.utc) - timedelta(hours=2)
        db.session.commit()

        self.login("admin@example.com", "AdminPass123!")
        resp = self.post("/admin/escalations/check")
        self.assertEqual(resp.status_code, 302)

        page = self.client.get("/admin/escalations")
        self.assertEqual(page.status_code, 200)
        self.assertIn(self.road.reference_number.encode(), page.data)
        self.assertIn(b"Escalations (1)", page.data)

        esc = Escalation.query.one()
        ack = self.client.post(f"/admin/escalations/{esc.id}/acknowledge", follow_redirects=True)
        self.assertEqual(ack.status_code, 200)
        self.assertIn(b"Escalation acknowledged.", ack.data)
        db.session.expire_all()
        self.assertEqual(db.session.get(Escalation, esc.id).status, "Acknowledged")

        # Detail view includes escalation history.
        detail = self.client.get(f"/officer/complaints/{self.road.id}")
        self.assertIn(b"Escalation history", detail.data)

    def test_acknowledge_missing_escalation_returns_404(self):
        self.login("admin@example.com", "AdminPass123!")
        self.assertEqual(self.post("/admin/escalations/9999/acknowledge").status_code, 404)


if __name__ == "__main__":
    unittest.main()
