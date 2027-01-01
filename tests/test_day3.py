import io
import os
import unittest
from datetime import datetime, timedelta, timezone

from models import Complaint, ComplaintUpdate, Department, Transfer, User, db
from services.assignment import create_complaint
from tests.test_day2 import BaseTestCase

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


class OfficerTestCase(BaseTestCase):
    def setUp(self):
        super().setUp()
        water = Department.query.filter_by(department_name="Water Department").first()
        self.add_user("Water Officer", "officer2@example.com", "Password123!", "officer", water.id)
        self.add_user("System Admin", "admin@example.com", "AdminPass123!", "admin")
        db.session.commit()
        self.resident = User.query.filter_by(email="resident1@example.com").first()
        self.road = create_complaint(self.resident, "Pothole", "Road damage", "Big pothole on road", "Main St")
        self.pipe = create_complaint(self.resident, "Burst pipe", "Water supply or pipeline problem",
                                     "Pipe burst near market", "Market Rd")

    def post(self, path, **data):
        return self.client.post(path, data=data)

    def resolve(self, complaint_id, evidence=None, notes="Fixed the road surface."):
        data = {"notes": notes}
        if evidence:
            data["evidence"] = evidence
        return self.client.post(f"/officer/complaints/{complaint_id}/resolve", data=data,
                                content_type="multipart/form-data")


class DashboardTests(OfficerTestCase):
    def test_officer_sees_only_own_department(self):
        self.login("officer1@example.com")
        resp = self.client.get("/officer/dashboard")
        self.assertIn(self.road.reference_number.encode(), resp.data)
        self.assertNotIn(self.pipe.reference_number.encode(), resp.data)

    def test_admin_sees_everything(self):
        self.login("admin@example.com", "AdminPass123!")
        resp = self.client.get("/officer/dashboard")
        self.assertIn(self.road.reference_number.encode(), resp.data)
        self.assertIn(self.pipe.reference_number.encode(), resp.data)

    def test_resident_forbidden(self):
        self.login()
        self.assertEqual(self.client.get("/officer/dashboard").status_code, 403)

    def test_anonymous_redirected_to_login(self):
        resp = self.client.get("/officer/dashboard")
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/login", resp.headers["Location"])

    def test_officer_login_lands_on_dashboard(self):
        resp = self.login("officer1@example.com")
        self.assertTrue(resp.headers["Location"].endswith("/officer/dashboard"))

    def test_overdue_filter(self):
        self.road.deadline = datetime.now(timezone.utc) - timedelta(hours=1)
        db.session.commit()
        self.login("officer1@example.com")
        resp = self.client.get("/officer/dashboard?filter=overdue")
        self.assertIn(self.road.reference_number.encode(), resp.data)
        self.assertIn(b"Overdue", resp.data)


class AccessTests(OfficerTestCase):
    def test_other_department_officer_cannot_view_or_act(self):
        self.login("officer2@example.com")  # Water officer, complaint belongs to Works
        cid = self.road.id
        self.assertEqual(self.client.get(f"/officer/complaints/{cid}").status_code, 404)
        self.assertEqual(self.post(f"/officer/complaints/{cid}/start").status_code, 404)
        self.assertEqual(self.resolve(cid).status_code, 404)
        self.assertEqual(db.session.get(Complaint, cid).status, "Assigned")


class ProgressTests(OfficerTestCase):
    def test_start_work_sets_status_and_notifies_resident(self):
        self.login("officer1@example.com")
        self.post(f"/officer/complaints/{self.road.id}/start")
        self.assertEqual(db.session.get(Complaint, self.road.id).status, "In Progress")
        self.client.post("/logout")
        self.login()
        resp = self.client.get(f"/resident/complaints/{self.road.id}")
        self.assertIn(b"Work has started", resp.data)

    def test_cannot_start_twice(self):
        self.login("officer1@example.com")
        self.post(f"/officer/complaints/{self.road.id}/start")
        resp = self.client.post(f"/officer/complaints/{self.road.id}/start", follow_redirects=True)
        self.assertIn(b"already started", resp.data)

    def test_internal_update_hidden_from_resident(self):
        self.login("officer1@example.com")
        self.post(f"/officer/complaints/{self.road.id}/update", message="Public note", visibility="Public")
        self.post(f"/officer/complaints/{self.road.id}/update", message="Secret note", visibility="Internal")
        self.client.post("/logout")
        self.login()
        resp = self.client.get(f"/resident/complaints/{self.road.id}")
        self.assertIn(b"Public note", resp.data)
        self.assertNotIn(b"Secret note", resp.data)

    def test_invalid_visibility_rejected(self):
        self.login("officer1@example.com")
        self.post(f"/officer/complaints/{self.road.id}/update", message="x note", visibility="Everyone")
        self.assertEqual(ComplaintUpdate.query.filter_by(message="x note").count(), 0)


class TransferTests(OfficerTestCase):
    def test_transfer_moves_complaint_and_resets_deadline(self):
        water = Department.query.filter_by(department_name="Water Department").first()
        old_deadline = datetime.now(timezone.utc) + timedelta(hours=1)
        self.road.deadline = old_deadline
        db.session.commit()

        self.login("officer1@example.com")
        resp = self.post(f"/officer/complaints/{self.road.id}/transfer",
                         to_department=water.id, reason="Actually a water main leak")
        self.assertTrue(resp.headers["Location"].endswith("/officer/dashboard"))

        db.session.expire_all()
        c = db.session.get(Complaint, self.road.id)
        self.assertEqual(c.current_department_id, water.id)
        self.assertEqual(c.status, "Assigned")
        self.assertGreater(c.deadline.replace(tzinfo=timezone.utc), old_deadline + timedelta(hours=60))
        t = Transfer.query.one()
        self.assertEqual(t.reason, "Actually a water main leak")
        self.assertEqual(t.from_department.department_name, "Works Department")

        # Original officer has lost access; the water officer now has it.
        self.assertEqual(self.client.get(f"/officer/complaints/{c.id}").status_code, 404)
        self.client.post("/logout")
        self.login("officer2@example.com")
        self.assertEqual(self.client.get(f"/officer/complaints/{c.id}").status_code, 200)

    def test_transfer_reason_is_internal_but_move_is_public(self):
        water = Department.query.filter_by(department_name="Water Department").first()
        self.login("officer1@example.com")
        self.post(f"/officer/complaints/{self.road.id}/transfer", to_department=water.id, reason="Private reason here")
        self.client.post("/logout")
        self.login()
        resp = self.client.get(f"/resident/complaints/{self.road.id}")
        self.assertIn(b"transferred to the Water Department", resp.data)
        self.assertNotIn(b"Private reason here", resp.data)

    def test_transfer_to_same_department_rejected(self):
        self.login("officer1@example.com")
        works = self.road.current_department_id
        self.post(f"/officer/complaints/{self.road.id}/transfer", to_department=works, reason="same dept reason")
        self.assertEqual(Transfer.query.count(), 0)

    def test_transfer_requires_reason(self):
        water = Department.query.filter_by(department_name="Water Department").first()
        self.login("officer1@example.com")
        self.post(f"/officer/complaints/{self.road.id}/transfer", to_department=water.id, reason="")
        self.assertEqual(Transfer.query.count(), 0)

    def test_admin_can_assign_unassigned_complaint(self):
        self.road.current_department_id = None
        self.road.status = "Submitted"
        db.session.commit()
        works = Department.query.filter_by(department_name="Works Department").first()
        self.login("admin@example.com", "AdminPass123!")
        self.post(f"/officer/complaints/{self.road.id}/transfer", to_department=works.id, reason="Manual assignment")
        db.session.expire_all()
        c = db.session.get(Complaint, self.road.id)
        self.assertEqual(c.current_department_id, works.id)
        self.assertEqual(c.status, "Assigned")
        self.assertEqual(Transfer.query.count(), 0)  # nothing to transfer *from*


class ResolveTests(OfficerTestCase):
    def test_resolve_with_evidence_and_resident_can_view_it(self):
        self.login("officer1@example.com")
        self.resolve(self.road.id, evidence=(io.BytesIO(PNG), "fixed.png"))
        db.session.expire_all()
        c = db.session.get(Complaint, self.road.id)
        self.assertEqual(c.status, "Resolved")
        self.assertIsNotNone(c.resolved_at)
        self.assertTrue(c.resolution_evidence.endswith(".png"))
        self.assertNotIn("fixed", c.resolution_evidence)  # random stored name
        self.assertTrue(os.path.exists(os.path.join(self.app.config["UPLOAD_FOLDER"], c.resolution_evidence)))

        self.client.post("/logout")
        self.login()
        resp = self.client.get(f"/evidence/{c.resolution_evidence}")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data, PNG)

    def test_resolve_without_evidence(self):
        self.login("officer1@example.com")
        self.resolve(self.road.id)
        self.assertEqual(db.session.get(Complaint, self.road.id).status, "Resolved")

    def test_evidence_not_visible_to_other_residents_or_anonymous(self):
        self.login("officer1@example.com")
        self.resolve(self.road.id, evidence=(io.BytesIO(PNG), "fixed.png"))
        name = db.session.get(Complaint, self.road.id).resolution_evidence
        self.client.post("/logout")
        self.assertEqual(self.client.get(f"/evidence/{name}").status_code, 302)
        self.login("resident2@example.com")
        self.assertEqual(self.client.get(f"/evidence/{name}").status_code, 404)

    def test_disguised_file_rejected(self):
        self.login("officer1@example.com")
        self.resolve(self.road.id, evidence=(io.BytesIO(b"MZ\x90\x00 not an image"), "virus.png"))
        self.assertEqual(db.session.get(Complaint, self.road.id).status, "Assigned")
        self.assertEqual(os.listdir(self.app.config["UPLOAD_FOLDER"]).count("virus.png"), 0)

    def test_disallowed_extension_rejected(self):
        self.login("officer1@example.com")
        self.resolve(self.road.id, evidence=(io.BytesIO(b"<script>alert(1)</script>"), "x.html"))
        self.assertEqual(db.session.get(Complaint, self.road.id).status, "Assigned")

    def test_resolve_requires_notes(self):
        self.login("officer1@example.com")
        self.resolve(self.road.id, notes="")
        self.assertEqual(db.session.get(Complaint, self.road.id).status, "Assigned")

    def test_resolved_complaint_is_locked(self):
        water = Department.query.filter_by(department_name="Water Department").first()
        self.login("officer1@example.com")
        self.resolve(self.road.id)
        self.post(f"/officer/complaints/{self.road.id}/update", message="late note", visibility="Public")
        self.post(f"/officer/complaints/{self.road.id}/transfer", to_department=water.id, reason="too late now")
        self.resolve(self.road.id, notes="second resolution")
        db.session.expire_all()
        c = db.session.get(Complaint, self.road.id)
        self.assertEqual(c.resolution_notes, "Fixed the road surface.")
        self.assertEqual(ComplaintUpdate.query.filter_by(message="late note").count(), 0)
        self.assertEqual(Transfer.query.count(), 0)


if __name__ == "__main__":
    unittest.main()
