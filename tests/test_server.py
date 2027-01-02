import sqlite3
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from server import COOKIE, create_app, create_user, disable_user, password_hash, reset_password, verify_password

HEADERS = {"X-PM-Client": "dashboard"}
PASSWORD = "example-test-passphrase"


class ControlCenterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "test.sqlite3"
        self.app = create_app(self.path, secure_cookie=False)
        for username, role, department in [
            ("admin", "admin", None), ("finance", "department", "finance"),
            ("operations", "department", "ops"),
        ]:
            create_user(self.path, username, PASSWORD, role, department)
        self.admin = TestClient(self.app)
        self.finance = TestClient(self.app)
        self.ops = TestClient(self.app)

    def tearDown(self):
        for client in (self.admin, self.finance, self.ops):
            client.close()
        self.temp.cleanup()

    def login(self, client, user, password=PASSWORD):
        response = client.post("/api/login", json={"username": user, "password": password}, headers=HEADERS)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("HttpOnly", response.headers["Set-Cookie"])
        self.assertIn("SameSite=strict", response.headers["Set-Cookie"])
        return {**HEADERS, "X-CSRF-Token": response.json()["user"]["csrf"]}

    def assign(self, headers, department="finance", title="Review project budget"):
        project = self.admin.post("/api/projects", headers=headers, json={"title": "Pilot project", "company": "Polaris"})
        self.assertEqual(project.status_code, 201, project.text)
        task = self.admin.post("/api/tasks", headers=headers, json={
            "project_id": project.json()["id"], "department": department, "title": title,
            "priority": "high", "due_date": "2027-01-31",
        })
        self.assertEqual(task.status_code, 201, task.text)
        self.assertEqual(task.json()["status"], "pending")
        return task.json()["id"]

    def transition(self, client, headers, task, status, expected):
        response = client.post(f"/api/tasks/{task}/status", headers=headers, json={"status": status})
        self.assertEqual(response.status_code, expected, response.text)

    def test_password_hashes_and_authentication(self):
        encoded = password_hash(PASSWORD)
        self.assertNotEqual(encoded, password_hash(PASSWORD))
        self.assertTrue(verify_password(PASSWORD, encoded))
        self.assertFalse(verify_password("wrong", encoded))
        self.assertEqual(self.admin.get("/api/dashboard").status_code, 401)
        self.assertEqual(self.admin.post("/api/login", json={"username": "admin", "password": "wrong"}, headers=HEADERS).status_code, 401)
        self.assertEqual(self.admin.get("/api/me").status_code, 401)
        headers = self.login(self.admin, "admin")
        token = self.admin.cookies.get(COOKIE)
        with sqlite3.connect(self.path) as db:
            self.assertNotEqual(db.execute("SELECT token_hash FROM sessions").fetchone()[0], token)
            stored = db.execute("SELECT password_hash FROM users WHERE username='admin'").fetchone()[0]
            self.assertNotIn(PASSWORD, stored)
        self.assertEqual(self.admin.post("/api/logout", json={}, headers=headers).status_code, 200)
        self.assertEqual(self.admin.get("/api/dashboard").status_code, 401)
        self.admin.cookies.set(COOKIE, token)
        self.assertEqual(self.admin.get("/api/me").status_code, 401)

    def test_permissions_workflow_and_audit(self):
        ah = self.login(self.admin, "admin")
        fh = self.login(self.finance, "finance")
        oh = self.login(self.ops, "operations")
        finance_task = self.assign(ah, "finance")
        ops_task = self.assign(ah, "ops")
        self.assertEqual(self.finance.post("/api/projects", json={"title":"Not allowed", "company":"A"}, headers=fh).status_code, 403)
        self.assertEqual(self.finance.post("/api/tasks", json={"project_id":1,"department":"finance","title":"A"}, headers=fh).status_code, 403)
        data = self.finance.get("/api/dashboard").json()
        self.assertEqual([t["id"] for t in data["tasks"]], [finance_task])
        self.assertEqual([d["id"] for d in data["departments"]], ["finance"])
        self.assertEqual(len(data["projects"]), 1)
        self.transition(self.finance, fh, ops_task, "in_progress", 404)
        self.transition(self.ops, oh, finance_task, "in_progress", 404)
        self.transition(self.finance, fh, finance_task, "approved", 403)
        self.transition(self.finance, fh, finance_task, "in_progress", 409)
        self.transition(self.admin, ah, finance_task, "completed", 409)
        self.transition(self.admin, ah, finance_task, "approved", 200)
        self.transition(self.admin, ah, finance_task, "rejected", 409)
        self.transition(self.finance, fh, finance_task, "in_progress", 200)
        self.transition(self.finance, fh, finance_task, "completed", 200)
        self.transition(self.finance, fh, finance_task, "in_progress", 409)
        self.transition(self.admin, ah, ops_task, "rejected", 200)
        self.transition(self.ops, oh, ops_task, "in_progress", 409)
        self.assertEqual(self.finance.get("/api/audit").status_code, 403)
        events = self.admin.get("/api/audit").json()["events"]
        self.assertEqual(len(events), 8)
        self.assertEqual(events[1]["actor"], "finance")
        self.assertEqual(events[1]["detail"], "in_progress -> completed")
        self.assertEqual(self.finance.get("/api/dashboard").json()["tasks"][0]["status"], "completed")

    def test_csrf_and_validation(self):
        self.assertEqual(self.admin.post("/api/login", json={"username":"admin","password":PASSWORD}).status_code, 403)
        self.assertEqual(self.admin.post("/api/login", headers={**HEADERS, "Sec-Fetch-Site":"cross-site"}, json={"username":"admin","password":PASSWORD}).status_code, 403)
        ah = self.login(self.admin, "admin")
        payload = {"title":"Project", "company":"Company"}
        self.assertEqual(self.admin.post("/api/projects", json=payload, headers=HEADERS).status_code, 403)
        self.assertEqual(self.admin.post("/api/projects", json=payload, headers={**HEADERS,"X-CSRF-Token":"wrong"}).status_code, 403)
        self.assertEqual(self.admin.post("/api/projects", json={"title":"  ", "company":"Company"}, headers=ah).status_code, 422)
        self.assertEqual(self.admin.post("/api/projects", json={**payload, "unknown":True}, headers=ah).status_code, 422)
        self.assertEqual(self.admin.post("/api/tasks", json={"project_id":999,"department":"ops","title":"A"}, headers=ah).status_code, 404)
        invalid = self.admin.post("/api/login", json={"username":"", "password":"secret-value"}, headers=HEADERS)
        self.assertEqual(invalid.status_code, 422)
        self.assertNotIn("secret-value", invalid.text)
        self.assertEqual(self.admin.post("/api/projects", headers=ah, json={"title":"X"*17000, "company":"Company"}).status_code, 413)
        self.assertEqual(self.admin.get("/").status_code, 200)
        self.assertIn("script-src 'self'", self.admin.get("/").headers["Content-Security-Policy"])
        self.assertEqual(self.admin.get("/server.py").status_code, 404)

    def test_shared_database_survives_restart(self):
        ah = self.login(self.admin, "admin")
        task = self.assign(ah)
        with TestClient(create_app(self.path, secure_cookie=False)) as restarted:
            self.login(restarted, "finance")
            tasks = restarted.get("/api/dashboard").json()["tasks"]
            self.assertEqual(tasks[0]["id"], task)
            self.assertEqual(tasks[0]["status"], "pending")

    def test_password_reset_disable_and_secure_cookie(self):
        self.login(self.finance, "finance")
        reset_password(self.path, "finance", "another-secure-passphrase")
        self.assertEqual(self.finance.get("/api/me").status_code, 401)
        self.login(self.finance, "finance", "another-secure-passphrase")
        disable_user(self.path, "finance")
        self.assertEqual(self.finance.get("/api/me").status_code, 401)
        self.assertEqual(self.finance.post("/api/login", headers=HEADERS, json={"username":"finance","password":"another-secure-passphrase"}).status_code, 401)
        with self.assertRaises(ValueError):
            disable_user(self.path, "admin")
        with TestClient(create_app(self.path, secure_cookie=True), base_url="https://testserver") as client:
            response = client.post("/api/login", headers=HEADERS, json={"username":"admin","password":PASSWORD})
            self.assertEqual(response.status_code, 200)
            self.assertIn("Secure", response.headers["Set-Cookie"])
            self.assertIn("max-age=", response.headers["Strict-Transport-Security"])
            self.assertEqual(client.get("/api/me").status_code, 200)

    def test_session_expiration(self):
        self.login(self.admin, "admin")
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE sessions SET expires_at=0")
        self.assertEqual(self.admin.get("/api/me").status_code, 401)

    def test_login_throttle(self):
        for _ in range(10):
            response = self.admin.post("/api/login", json={"username":"admin","password":"wrong"}, headers=HEADERS)
            self.assertEqual(response.status_code, 401)
        self.assertEqual(self.admin.post("/api/login", json={"username":"admin","password":PASSWORD}, headers=HEADERS).status_code, 429)


if __name__ == "__main__":
    unittest.main()
