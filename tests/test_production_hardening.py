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

    def test_r2_upload_and_download_integration(self):
        from unittest.mock import MagicMock
        from backend import supporting_service

        # Create an employee and an approved request to attach a receipt to
        with database.get_connection() as conn:
            emp_id = "emp-r2-test"
            role_row = conn.execute("SELECT id FROM roles WHERE name='Employee'").fetchone()
            conn.execute(
                "INSERT INTO users (id, username, email, role_id, is_active, created_at, updated_at) "
                "VALUES (?, 'R2 Emp', 'r2emp@example.com', ?, 1, '2026-11-30T00:00:00Z', '2026-11-30T00:00:00Z')",
                (emp_id, role_row["id"]),
            )
            conn.execute(
                "INSERT INTO projects (id, name, is_active, created_at, updated_at) "
                "VALUES ('proj-r2', 'R2 Project', 1, '2026-11-30T00:00:00Z', '2026-11-30T00:00:00Z')"
            )
            conn.execute(
                "INSERT INTO ledgers (id, name, is_active, created_at, updated_at) "
                "VALUES ('ledg-r2', 'R2 Ledger', 1, '2026-11-30T00:00:00Z', '2026-11-30T00:00:00Z')"
            )
            conn.execute(
                "INSERT INTO categories (id, name, is_active, created_at, updated_at) "
                "VALUES ('cat-r2', 'R2 Category', 1, '2026-11-30T00:00:00Z', '2026-11-30T00:00:00Z')"
            )
            mgr_row = conn.execute("SELECT id FROM users WHERE email='director@example.com'").fetchone()
            conn.execute(
                "INSERT INTO petty_cash_requests "
                "(id, requester_id, approving_manager_id, amount, purpose, project_id, ledger_id, category_id, request_date, status, created_at, updated_at) "
                "VALUES ('req-r2-1', ?, ?, 100.00, 'R2 Test', 'proj-r2', 'ledg-r2', 'cat-r2', '2026-11-30', 'APPROVED', '2026-11-30T00:00:00Z', '2026-11-30T00:00:00Z')",
                (emp_id, mgr_row["id"]),
            )
            conn.commit()

        pdf_bytes = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF"
        mock_r2 = MagicMock()
        mock_body = MagicMock()
        mock_body.read.return_value = pdf_bytes
        mock_r2.get_object.return_value = {"Body": mock_body}

        r2_env = {
            "R2_ENDPOINT_URL": "https://example.r2.cloudflarestorage.com",
            "R2_BUCKET_NAME": "pettycash-receipts",
            "R2_ACCESS_KEY_ID": "test-key",
            "R2_SECRET_ACCESS_KEY": "test-secret",
            "SUPPORTING_FILES_DIR": os.path.join(self.tmp_dir.name, "files"),
        }
        with patch.dict(os.environ, r2_env), patch(
            "backend.supporting_service._get_r2_client", return_value=mock_r2
        ):
            uploaded = supporting_service.upload_supporting_file(
                request_id="req-r2-1",
                uploader_id=emp_id,
                filename="receipt.pdf",
                content_type="application/pdf",
                content=pdf_bytes,
            )
            mock_r2.put_object.assert_called_once()
            put_kwargs = mock_r2.put_object.call_args.kwargs
            self.assertEqual(put_kwargs["Bucket"], "pettycash-receipts")
            self.assertTrue(put_kwargs["Key"].startswith("receipts/"))

            # Verify file_data is NULL in DB (not bloated with base64)
            with database.get_connection() as conn:
                db_row = conn.execute(
                    "SELECT storage_key, file_data FROM supporting_files WHERE id=?",
                    (uploaded["id"],),
                ).fetchone()
            self.assertIsNone(db_row["file_data"])
            self.assertTrue(db_row["storage_key"].startswith("receipts/"))

            # Remove local cached copy and verify download fetches from R2
            local_file = Path(r2_env["SUPPORTING_FILES_DIR"]) / db_row["storage_key"]
            local_file.unlink(missing_ok=True)
            meta, downloaded_path = supporting_service.get_supporting_file(
                uploaded["id"], emp_id, "Employee"
            )
            mock_r2.get_object.assert_called_once()
            self.assertEqual(downloaded_path.read_bytes(), pdf_bytes)
