"""Integration tests for the Asterion Nexus REST API."""
import os
import tempfile
import unittest
from datetime import date, timedelta
from nexus import create_app


class NexusApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        db_path = os.path.join(self.temp_dir.name, "test_nexus.db")
        self.app = create_app({"TESTING": True, "SECRET_KEY": "test-secret", "DATABASE_PATH": db_path})
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def login(self, username, password):
        response = self.client.post("/api/auth/login", json={"username": username, "password": password})
        self.assertEqual(response.status_code, 200, response.get_json())

    def test_resource_requires_two_independent_approvals(self):
        self.login("author", "author123")
        created = self.client.post("/api/resources", json={
            "title": "Test resource", "content": "Version one content", "category": "Procedure"
        })
        self.assertEqual(created.status_code, 201, created.get_json())
        resource_id = created.get_json()["id"]
        self.assertEqual(self.client.post(f"/api/resources/{resource_id}/submit", json={}).status_code, 200)

        self.client.post("/api/auth/logout", json={})
        self.login("reviewer1", "reviewer123")
        first = self.client.post(f"/api/resources/{resource_id}/review", json={"decision": "approved"})
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.get_json()["resource_status"], "in_review")

        self.client.post("/api/auth/logout", json={})
        self.login("reviewer2", "reviewer123")
        second = self.client.post(f"/api/resources/{resource_id}/review", json={"decision": "approved"})
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.get_json()["resource_status"], "approved")

    def test_booking_rejects_overlapping_confirmed_reservation(self):
        self.login("pm", "pm123")
        specialists = self.client.get("/api/specialists").get_json()["specialists"]
        specialist = specialists[0]
        certification = specialist["certifications"][0]
        start = (date.today() + timedelta(days=20)).isoformat()
        end = (date.today() + timedelta(days=22)).isoformat()
        payload = {
            "specialist_id": specialist["id"], "project_name": "Project North", "client_name": "Client A",
            "start_date": start, "end_date": end, "required_certification": certification["name"],
            "client_accepted": True,
        }
        first = self.client.post("/api/bookings", json=payload)
        self.assertEqual(first.status_code, 201, first.get_json())
        payload["project_name"] = "Project South"
        conflict = self.client.post("/api/bookings", json=payload)
        self.assertEqual(conflict.status_code, 409)

    def test_signed_inspection_is_immutable_and_amendments_are_separate(self):
        self.login("engineer", "engineer123")
        created = self.client.post("/api/inspections", json={
            "client_uuid": "test-inspection-unique-001", "project_name": "Test Project", "site": "London Site",
            "observations": [{"observation_text": "Initial finding", "severity": "medium"}],
        })
        self.assertEqual(created.status_code, 201)
        inspection_id = created.get_json()["id"]
        self.assertEqual(self.client.post(f"/api/inspections/{inspection_id}/submit", json={}).status_code, 200)

        self.client.post("/api/auth/logout", json={})
        self.login("client", "client123")
        signed = self.client.post(f"/api/inspections/{inspection_id}/sign", json={"client_signature": "Client Representative"})
        self.assertEqual(signed.status_code, 200)

        self.client.post("/api/auth/logout", json={})
        self.login("engineer", "engineer123")
        blocked = self.client.post(f"/api/inspections/{inspection_id}/observations", json={"observation_text": "Attempt to alter signed record"})
        self.assertEqual(blocked.status_code, 409)
        amendment = self.client.post(f"/api/inspections/{inspection_id}/amendments", json={"amendment_text": "Later consolidated note"})
        self.assertEqual(amendment.status_code, 201)
        details = self.client.get(f"/api/inspections/{inspection_id}").get_json()
        self.assertEqual(details["inspection"]["status"], "signed")
        self.assertEqual(len(details["observations"]), 1)
        self.assertEqual(len(details["amendments"]), 1)

    def test_offline_sync_is_idempotent(self):
        self.login("engineer", "engineer123")
        record = {"client_uuid": "offline-record-001", "project_name": "Offline Project", "site": "Remote Site"}
        first = self.client.post("/api/inspections/sync", json={"records": [record]})
        second = self.client.post("/api/inspections/sync", json={"records": [record]})
        self.assertEqual(len(first.get_json()["synced"]), 1)
        self.assertEqual(len(second.get_json()["duplicates"]), 1)
        all_records = self.client.get("/api/inspections").get_json()["inspections"]
        self.assertEqual(sum(1 for item in all_records if item["project_name"] == "Offline Project"), 1)


if __name__ == "__main__":
    unittest.main()
