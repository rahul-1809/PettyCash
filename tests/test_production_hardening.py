import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import database
from backend.main import app


class ProductionHardeningTests(unittest.TestCase):
    def setUp(self):
        self.original_db_path = database.DB_PATH
        self.original_database_url = database.DATABASE_URL
        self.tmp_dir = tempfile.TemporaryDirectory()
        database.DATABASE_URL = None
        database.DB_PATH = os.path.join(self.tmp_dir.name, "test_prod_hardening.db")
        database.init_db()
        self.client = TestClient(app)

        # Bootstrap director
        res = self.client.post(
            "/api/auth/bootstrap",
            json={
                "username": "Director",
                "email": "director@example.com",
                "password": "DirectorStrongPassword123!",
            },
        )
        self.assertEqual(res.status_code, 200)

    def tearDown(self):
        database.DB_PATH = self.original_db_path
        database.DATABASE_URL = self.original_database_url
        self.tmp_dir.cleanup()

    def test_cookie_login_and_logout_flow(self):
        login_res = self.client.post(
            "/api/auth/login",
            json={"email": "director@example.com", "password": "DirectorStrongPassword123!"},
        )
        self.assertEqual(login_res.status_code, 200)
        self.assertIn("pettycash_auth_token", login_res.cookies)

        # Security headers check
        self.assertEqual(login_res.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(login_res.headers.get("X-Frame-Options"), "DENY")
        self.assertIn("Content-Security-Policy", login_res.headers)

        # Authenticated request using only HttpOnly cookie (no Authorization header)
        me_res = self.client.get("/api/auth/me")
        self.assertEqual(me_res.status_code, 200)
        self.assertEqual(me_res.json()["email"], "director@example.com")

        # Logout clears cookie and revokes session
        logout_res = self.client.post("/api/auth/logout")
        self.assertEqual(logout_res.status_code, 200)
        me_after = self.client.get("/api/auth/me")
        self.assertEqual(me_after.status_code, 401)

    def test_supporting_file_download_requires_auth(self):
        res = self.client.get("/api/supporting-files/nonexistent-file-id")
        self.assertEqual(res.status_code, 401)

    def test_email_outbox_persists_enqueued_emails(self):
        from backend.notification_service import enqueue_email

        with patch("backend.notification_service._ensure_worker_started"):
            enqueue_email("user@example.com", "Test Outbox", "Hello outbox")

        with database.get_connection() as conn:
            row = conn.execute(
                "SELECT recipient_email, subject, status FROM email_outbox WHERE recipient_email=?",
                ("user@example.com",),
            ).fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row["subject"], "Test Outbox")
        self.assertEqual(row["status"], "PENDING")

    def test_restore_guard_when_postgres_active(self):
        from backend import operations_service

        database.DATABASE_URL = "postgresql://user:pass@localhost:5432/db"
        try:
            with self.assertRaises(RuntimeError):
                operations_service.restore_database_backup("some-backup-id")
        finally:
            database.DATABASE_URL = None
