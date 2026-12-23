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

    def test_custom_timestamp_range_report_and_exports(self):
        # Log in as Director
        login_res = self.client.post(
            "/api/auth/login",
            json={"email": "director@example.com", "password": "DirectorStrongPassword123!"},
        )
        self.assertEqual(login_res.status_code, 200)

        # Seed main cash account and 3 ledger entries across different timestamps
        with database.get_connection() as conn:
            dir_row = conn.execute("SELECT id FROM users WHERE email='director@example.com'").fetchone()
            conn.execute(
                "UPDATE cash_accounts SET opening_balance = 1000.00 WHERE id = 'system-main-cash'"
            )
            conn.execute(
                "UPDATE cash_account_balances SET current_balance = 1200.00 WHERE cash_account_id = 'system-main-cash'"
            )
            # Entry 1: Before range (2026-11-05) -> +500 inflow -> opening for 11-10..11-12T15:00 should be 1500
            conn.execute(
                "INSERT INTO ledger_adjustments (id, cash_account_id, adjustment_type, direction, amount, effective_date, reason, created_by, created_at) "
                "VALUES ('adj-1', 'system-main-cash', 'ADJUSTMENT', 'INFLOW', 500.00, '2026-11-05', 'Before range', ?, '2026-11-05T10:00:00Z')",
                (dir_row["id"],),
            )
            # Entry 2: Inside range (2026-11-12T10:30:00Z) -> -200 outflow
            conn.execute(
                "INSERT INTO ledger_adjustments (id, cash_account_id, adjustment_type, direction, amount, effective_date, reason, created_by, created_at) "
                "VALUES ('adj-2', 'system-main-cash', 'ADJUSTMENT', 'OUTFLOW', 200.00, '2026-11-12', 'Inside range', ?, '2026-11-12T10:30:00Z')",
                (dir_row["id"],),
            )
            # Entry 3: After range (2026-11-12T18:00:00Z, after end_ts 15:00) -> -100 outflow
            conn.execute(
                "INSERT INTO ledger_adjustments (id, cash_account_id, adjustment_type, direction, amount, effective_date, reason, created_by, created_at) "
                "VALUES ('adj-3', 'system-main-cash', 'ADJUSTMENT', 'OUTFLOW', 100.00, '2026-11-12', 'After end_ts', ?, '2026-11-12T18:00:00Z')",
                (dir_row["id"],),
            )
            conn.commit()

        res = self.client.get(
            "/api/reports/monthly",
            params={"start_date": "2026-11-10T00:00", "end_date": "2026-11-12T15:00"},
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["mode"], "range")
        self.assertEqual(data["opening_balance"], 1500.0)
        self.assertEqual(data["total_receipts"], 0.0)
        self.assertEqual(data["total_payments"], 200.0)
        self.assertEqual(data["closing_balance"], 1300.0)
        self.assertEqual(data["posted_count"], 1)

        excel_res = self.client.get(
            "/api/reports/monthly/excel",
            params={"start_date": "2026-11-10T00:00", "end_date": "2026-11-12T15:00"},
        )
        self.assertEqual(excel_res.status_code, 200)
        self.assertIn("2026_11_10_to_2026_11_12.xlsx", excel_res.headers.get("content-disposition", ""))

        zip_res = self.client.get(
            "/api/reports/monthly/zip",
            params={"start_date": "2026-11-10T00:00", "end_date": "2026-11-12T15:00"},
        )
        self.assertEqual(zip_res.status_code, 200)
        self.assertIn("2026_11_10_to_2026_11_12.zip", zip_res.headers.get("content-disposition", ""))

        bad_res = self.client.get(
            "/api/reports/monthly",
            params={"start_date": "2026-11-15", "end_date": "2026-11-10"},
        )
        self.assertEqual(bad_res.status_code, 400)

    def test_reversed_company_receipt_not_counted_as_payment_in_reports(self):
        from backend.receipt_service import create_company_receipt
        from backend.financial_control_service import reverse_company_receipt
        from backend.report_service import get_monthly_report_data

        with database.get_connection() as conn:
            fin_role = conn.execute("SELECT id FROM roles WHERE name='Finance'").fetchone()
            fin_id = "fin-rev-test"
            conn.execute(
                "INSERT INTO users (id, username, email, role_id, is_active, created_at, updated_at) "
                "VALUES (?, 'Fin Rev', 'finrev@example.com', ?, 1, '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z')",
                (fin_id, fin_role["id"]),
            )
            conn.execute("UPDATE cash_accounts SET opening_balance = 10000.00 WHERE id = 'system-main-cash'")
            conn.execute("UPDATE cash_account_balances SET current_balance = 10000.00 WHERE cash_account_id = 'system-main-cash'")
            conn.commit()

        rcpt = create_company_receipt(
            admin_id=fin_id,
            amount="1000.00",
            receipt_date="2026-12-01",
            description="Petty Cash",
        )
        reverse_company_receipt(
            receipt_id=rcpt["id"],
            admin_id=fin_id,
            reason="Demo Reverse",
            effective_date="2026-12-01",
        )

        report = get_monthly_report_data("2026-12")
        self.assertEqual(report["opening_balance"], 10000.0)
        self.assertEqual(report["total_receipts"], 0.0)
        self.assertEqual(report["total_payments"], 0.0)
        self.assertEqual(report["closing_balance"], 10000.0)
        self.assertEqual(report["posted_count"], 0)

    def test_signed_supporting_file_download_for_excel_links(self):
        from backend import supporting_service

        with database.get_connection() as conn:
            emp_id = "emp-sig-test"
            role_row = conn.execute("SELECT id FROM roles WHERE name='Employee'").fetchone()
            mgr_row = conn.execute("SELECT id FROM users WHERE email='director@example.com'").fetchone()
            conn.execute(
                "INSERT INTO users (id, username, email, role_id, is_active, created_at, updated_at) "
                "VALUES (?, 'Sig Emp', 'sigemp@example.com', ?, 1, '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z')",
                (emp_id, role_row["id"]),
            )
            conn.execute(
                "INSERT INTO projects (id, name, is_active, created_at, updated_at) "
                "VALUES ('proj-sig', 'Sig Project', 1, '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z')"
            )
            conn.execute(
                "INSERT INTO ledgers (id, name, is_active, created_at, updated_at) "
                "VALUES ('ledg-sig', 'Sig Ledger', 1, '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z')"
            )
            conn.execute(
                "INSERT INTO categories (id, name, is_active, created_at, updated_at) "
                "VALUES ('cat-sig', 'Sig Category', 1, '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z')"
            )
            conn.execute(
                "INSERT INTO petty_cash_requests "
                "(id, requester_id, approving_manager_id, amount, purpose, project_id, ledger_id, category_id, request_date, status, created_at, updated_at) "
                "VALUES ('req-sig-1', ?, ?, 50.00, 'Sig Test', 'proj-sig', 'ledg-sig', 'cat-sig', '2026-12-01', 'POSTED', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z')",
                (emp_id, mgr_row["id"]),
            )
            conn.commit()

        pdf_bytes = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF"
        with patch.dict(os.environ, {"SUPPORTING_FILES_DIR": os.path.join(self.tmp_dir.name, "sig_files")}):
            uploaded = supporting_service.upload_supporting_file(
                request_id="req-sig-1",
                uploader_id=emp_id,
                filename="voucher.pdf",
                content_type="application/pdf",
                content=pdf_bytes,
            )
            file_id = uploaded["id"]
            qs = supporting_service.create_signed_file_params(file_id)

            # Unsigned unauthenticated request -> 401
            unauth_res = self.client.get(f"/api/supporting-files/{file_id}/download")
            self.assertEqual(unauth_res.status_code, 401)

            # Tampered signature -> 401
            bad_sig_res = self.client.get(f"/api/supporting-files/{file_id}/download?exp=9999999999&sig=bad")
            self.assertEqual(bad_sig_res.status_code, 401)

            # Valid signed URL -> 200
            ok_res = self.client.get(f"/api/supporting-files/{file_id}/download?{qs}")
            self.assertEqual(ok_res.status_code, 200)
            self.assertEqual(ok_res.content, pdf_bytes)

    def test_weekly_backup_uploads_to_r2_and_skips_when_fresh(self):
        from unittest.mock import MagicMock
        from backend import operations_service

        mock_r2 = MagicMock()
        r2_env = {
            "R2_ENDPOINT_URL": "https://example.r2.cloudflarestorage.com",
            "R2_BUCKET_NAME": "pettycash-receipts",
            "R2_ACCESS_KEY_ID": "test-key",
            "R2_SECRET_ACCESS_KEY": "test-secret",
            "BACKUP_DIR": os.path.join(self.tmp_dir.name, "backups"),
        }
        with patch.dict(os.environ, r2_env), patch(
            "backend.operations_service._get_r2_client", return_value=mock_r2
        ):
            # First run: no backups exist -> creates backup and uploads to R2
            first = operations_service.run_weekly_backup_if_due(max_age_days=7)
            self.assertIsNotNone(first)
            self.assertTrue(first["r2_key"].startswith("backups/"))
            self.assertEqual(first["storage_location"], "Cloudflare R2 + PostgreSQL Database")
            mock_r2.put_object.assert_called_once()

            # Second run immediately after -> skips because latest backup < 7 days old
            second = operations_service.run_weekly_backup_if_due(max_age_days=7)
            self.assertIsNone(second)
            mock_r2.put_object.assert_called_once()

    def test_reset_database_clears_tables_and_r2_bucket(self):
        from unittest.mock import MagicMock
        from scripts.reset_database import reset_database

        mock_r2 = MagicMock()
        mock_r2.list_objects_v2.return_value = {
            "Contents": [{"Key": "receipts/2026/12/a.pdf"}, {"Key": "backups/2026/12/b.db"}],
            "IsTruncated": False,
        }
        r2_env = {
            "R2_ENDPOINT_URL": "https://example.r2.cloudflarestorage.com",
            "R2_BUCKET_NAME": "pettycash-receipts",
            "R2_ACCESS_KEY_ID": "test-key",
            "R2_SECRET_ACCESS_KEY": "test-secret",
        }
        with patch.dict(os.environ, r2_env), patch(
            "scripts.reset_database._get_r2_client", return_value=mock_r2
        ):
            reset_database(force=True)

        mock_r2.delete_objects.assert_called_once_with(
            Bucket="pettycash-receipts",
            Delete={"Objects": [{"Key": "receipts/2026/12/a.pdf"}, {"Key": "backups/2026/12/b.db"}], "Quiet": True},
        )
        with database.get_connection() as conn:
            users_count = conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
            bal = conn.execute("SELECT current_balance FROM cash_account_balances WHERE cash_account_id='system-main-cash'").fetchone()["current_balance"]
        self.assertEqual(users_count, 0)
        self.assertEqual(float(bal), 0.0)

    def test_sync_session_to_reports_and_edit_report_entry(self):
        from backend.auth_service import hash_password

        with database.get_connection() as conn:
            fin_role = conn.execute("SELECT id FROM roles WHERE name='Finance'").fetchone()
            fin_id = "fin-sync-test"
            conn.execute(
                "INSERT INTO users (id, username, email, password_hash, role_id, is_active, created_at, updated_at) "
                "VALUES (?, 'Fin Sync', 'finsync@example.com', ?, ?, 1, '2026-11-01T00:00:00Z', '2026-11-01T00:00:00Z')",
                (fin_id, hash_password("FinanceStrongPass123!"), fin_role["id"]),
            )
            conn.execute("UPDATE cash_accounts SET opening_balance = 1000.00 WHERE id = 'system-main-cash'")
            conn.execute("UPDATE cash_account_balances SET current_balance = 1000.00 WHERE cash_account_id = 'system-main-cash'")
            conn.commit()

        # Log in as Finance
        login_res = self.client.post(
            "/api/auth/login",
            json={"email": "finsync@example.com", "password": "FinanceStrongPass123!"},
        )
        self.assertEqual(login_res.status_code, 200)

        # Create a Spreadsheet Utility session with transactions across Nov & Dec (unsorted)
        sess_res = self.client.post(
            "/api/sessions",
            json={
                "name": "Excel Import",
                "opening_balance": 1000.0,
                "start_date": "2026-11-01",
                "end_date": "2026-12-31",
                "transactions": [
                    {"date": "2026-12-05", "ledger": "Travel", "memo": "Flight", "receipt": 0, "payment": 1500, "category": "Travel", "project": "ProjA", "approved": "Rajesh Sir", "requested_by": "Abhilash"},
                    {"date": "2026-11-10", "ledger": "Cash", "memo": "Topup", "receipt": 300, "payment": 0, "category": "Cash replenishment", "project": "HQ", "approved": "Rahul", "requested_by": "RTeam"},
                ],
            },
        )
        self.assertEqual(sess_res.status_code, 200)
        session_id = sess_res.json()["id"]

        # Move session to Reports
        sync_res = self.client.post(f"/api/sessions/{session_id}/sync-to-reports")
        self.assertEqual(sync_res.status_code, 200)
        self.assertEqual(sync_res.json()["imported_receipts"], 1)
        self.assertEqual(sync_res.json()["imported_payments"], 1)

        # Duplicate sync is blocked
        dup_res = self.client.post(f"/api/sessions/{session_id}/sync-to-reports")
        self.assertEqual(dup_res.status_code, 400)

        # Verify vault balance reflects negative balance: 1000 + 300 - 1500 = -200
        bal_res = self.client.get("/api/cash-balance")
        self.assertEqual(bal_res.status_code, 200)
        self.assertEqual(float(bal_res.json()["current_balance"]), -200.0)

        # Verify Dec report has Flight payment and can be edited by Finance
        dec_report = self.client.get("/api/reports/monthly?month=2026-12").json()
        self.assertEqual(dec_report["opening_balance"], 1300.0)
        self.assertEqual(dec_report["total_payments"], 1500.0)
        self.assertEqual(dec_report["closing_balance"], -200.0)
        self.assertEqual(dec_report["posted_entries"][0]["approved_by"], "Rajesh Sir")
        self.assertEqual(dec_report["posted_entries"][0]["requested_by"], "Abhilash")

        entry_id = dec_report["posted_entries"][0]["id"]
        edit_res = self.client.put(
            f"/api/reports/entries/{entry_id}",
            json={
                "effective_date": "2026-12-06",
                "amount": 500.0,
                "description": "Flight Updated",
                "ledger": "Travel",
                "category": "Travel",
                "project": "ProjA",
                "notes": "Edited by Finance",
                "approved_by": "Director Name",
                "requested_by": "Requester Name",
            },
        )
        self.assertEqual(edit_res.status_code, 200)
        dec_after_edit = self.client.get("/api/reports/monthly?month=2026-12").json()
        self.assertEqual(dec_after_edit["posted_entries"][0]["approved_by"], "Director Name")
        self.assertEqual(dec_after_edit["posted_entries"][0]["requested_by"], "Requester Name")

        # Vault balance reconciled from -200 to +800 (payment reduced by 1000)
        bal_after = self.client.get("/api/cash-balance").json()
        self.assertEqual(float(bal_after["current_balance"]), 800.0)

        # Add a 3rd row to the SAME session, save, and sync again -> only the new row is moved
        upd_sess = self.client.put(
            f"/api/sessions/{session_id}",
            json={
                "name": "Excel Import",
                "opening_balance": 1000.0,
                "start_date": "2026-11-01",
                "end_date": "2026-12-31",
                "transactions": [
                    {"date": "2026-12-05", "ledger": "Travel", "memo": "Flight", "receipt": 0, "payment": 1500, "category": "Travel", "project": "ProjA"},
                    {"date": "2026-11-10", "ledger": "Cash", "memo": "Topup", "receipt": 300, "payment": 0, "category": "Cash replenishment", "project": "HQ"},
                    {"date": "2026-12-08", "ledger": "Office", "memo": "Stationery", "receipt": 0, "payment": 200, "category": "Supplies", "project": "ProjB"},
                ],
            },
        )
        self.assertEqual(upd_sess.status_code, 200)

        sync2_res = self.client.post(f"/api/sessions/{session_id}/sync-to-reports")
        self.assertEqual(sync2_res.status_code, 200)
        self.assertEqual(sync2_res.json()["imported_receipts"], 0)
        self.assertEqual(sync2_res.json()["imported_payments"], 1)

        # Verify unique projects & ledgers were synced into catalog tables (and categories were NOT)
        with database.get_connection() as conn:
            proj_names = {r["name"] for r in conn.execute("SELECT name FROM projects").fetchall()}
            ledg_names = {r["name"] for r in conn.execute("SELECT name FROM ledgers").fetchall()}
            cat_names = {r["name"] for r in conn.execute("SELECT name FROM categories").fetchall()}
        self.assertIn("ProjB", proj_names)
        self.assertIn("Office", ledg_names)
        self.assertNotIn("Supplies", cat_names)

        # Balance should now be 800 - 200 = 600
        self.assertEqual(float(self.client.get("/api/cash-balance").json()["current_balance"]), 600.0)

        # Delete the edited Flight entry from Reports -> balance returns to 600 + 500 = 1100
        del_res = self.client.delete(f"/api/reports/entries/{entry_id}")
        self.assertEqual(del_res.status_code, 200)
        self.assertEqual(float(self.client.get("/api/cash-balance").json()["current_balance"]), 1100.0)
        dec_after_del = self.client.get("/api/reports/monthly?month=2026-12").json()
        self.assertEqual(dec_after_del["posted_count"], 1)
        self.assertEqual(dec_after_del["posted_entries"][0]["description"], "Stationery")

        # Re-sync the session after accidental delete -> deleted Flight row is re-imported!
        resync_res = self.client.post(f"/api/sessions/{session_id}/sync-to-reports")
        self.assertEqual(resync_res.status_code, 200)
        self.assertEqual(resync_res.json()["imported_payments"], 1)
        dec_after_resync = self.client.get("/api/reports/monthly?month=2026-12").json()
        self.assertEqual(dec_after_resync["posted_count"], 2)

        # Delete the synced receipt entry (2026-11 Topup) and re-sync -> must not collide on receipt_reference
        nov_entries = self.client.get("/api/reports/monthly?month=2026-11").json()["posted_entries"]
        nov_receipt_id = nov_entries[0]["id"]
        self.assertEqual(self.client.delete(f"/api/reports/entries/{nov_receipt_id}").status_code, 200)
        resync_rcpt = self.client.post(f"/api/sessions/{session_id}/sync-to-reports")
        self.assertEqual(resync_rcpt.status_code, 200)
        self.assertEqual(resync_rcpt.json()["imported_receipts"], 1)

        # Verify /api/projects and /api/ledgers are accessible to Director (non-Finance role)
        self.client.post(
            "/api/auth/login",
            json={"email": "director@example.com", "password": "DirectorStrongPassword123!"},
        )
        self.assertEqual(self.client.get("/api/projects").status_code, 200)
        self.assertEqual(self.client.get("/api/ledgers").status_code, 200)

    def test_credit_card_utility_crud_filtering_and_rbac(self):
        from backend.auth_service import hash_password

        with database.get_connection() as conn:
            fin_role = conn.execute("SELECT id FROM roles WHERE name='Finance'").fetchone()
            mgr_role = conn.execute("SELECT id FROM roles WHERE name='Manager'").fetchone()
            conn.execute(
                "INSERT INTO users (id, username, email, password_hash, role_id, is_active, created_at, updated_at) "
                "VALUES ('cc-fin', 'CC Fin', 'ccfin@example.com', ?, ?, 1, '2026-11-01T00:00:00Z', '2026-11-01T00:00:00Z')",
                (hash_password("FinanceStrongPassword123!"), fin_role["id"]),
            )
            conn.execute(
                "INSERT INTO users (id, username, email, password_hash, role_id, is_active, created_at, updated_at) "
                "VALUES ('cc-mgr', 'CC Mgr', 'ccmgr@example.com', ?, ?, 1, '2026-11-01T00:00:00Z', '2026-11-01T00:00:00Z')",
                (hash_password("ManagerStrongPassword123!"), mgr_role["id"]),
            )
            conn.commit()

        # Finance logs in
        login_res = self.client.post(
            "/api/auth/login",
            json={"email": "ccfin@example.com", "password": "FinanceStrongPassword123!"},
        )
        self.assertEqual(login_res.status_code, 200)

        # Create two credit cards
        c1 = self.client.post("/api/credit-cards", json={"name": "HDFC Corporate"})
        self.assertEqual(c1.status_code, 200)
        c1_id = c1.json()["id"]
        c2 = self.client.post("/api/credit-cards", json={"name": "ICICI Platinum"})
        self.assertEqual(c2.status_code, 200)
        c2_id = c2.json()["id"]

        # Duplicate name rejected
        dup = self.client.post("/api/credit-cards", json={"name": "hdfc corporate"})
        self.assertEqual(dup.status_code, 400)

        # Add entries for both cards
        e1 = self.client.post(
            "/api/credit-card-entries",
            json={
                "card_id": c1_id,
                "date": "2026-12-01",
                "ledger": "Credit Card",
                "memo": "AWS Hosting",
                "receipt": 0,
                "payment": 2500,
                "approved_by": "Director",
                "requested_by": "Rahul",
                "category": "Cloud",
                "project": "Infra",
                "notes": "Monthly bill",
            },
        )
        self.assertEqual(e1.status_code, 200)
        e1_id = e1.json()["id"]

        e2 = self.client.post(
            "/api/credit-card-entries",
            json={
                "card_id": c2_id,
                "date": "2026-12-02",
                "ledger": "Credit Card",
                "memo": "Flight Booking",
                "receipt": 0,
                "payment": 4000,
                "approved_by": "Director",
                "requested_by": "Bhaskar",
                "category": "Travel",
                "project": "SiteVisit",
            },
        )
        self.assertEqual(e2.status_code, 200)

        # Filter by HDFC Corporate -> only 1 entry, total_payments == 2500
        ws_hdfc = self.client.get(f"/api/credit-card-entries?card_id={c1_id}")
        self.assertEqual(ws_hdfc.status_code, 200)
        self.assertEqual(len(ws_hdfc.json()["transactions"]), 1)
        self.assertEqual(ws_hdfc.json()["transactions"][0]["card"], "HDFC Corporate")
        self.assertEqual(ws_hdfc.json()["summary"]["total_payments"], 2500.0)
        self.assertEqual(ws_hdfc.json()["pagination"]["total"], 1)
        self.assertEqual(ws_hdfc.json()["pagination"]["total_pages"], 1)

        # Period filtering: Dec 02 only -> 1 entry (4000) and opening_balance carries -2500 from Dec 01
        ws_period = self.client.get("/api/credit-card-entries?start_date=2026-12-02&end_date=2026-12-02")
        self.assertEqual(ws_period.status_code, 200)
        self.assertEqual(len(ws_period.json()["transactions"]), 1)
        self.assertEqual(ws_period.json()["opening_balance"], -2500.0)
        self.assertEqual(ws_period.json()["summary"]["total_payments"], 4000.0)

        # Excel & ZIP export endpoints return valid binary files
        exp_xlsx = self.client.post(
            "/api/credit-card-entries/export",
            json={
                "opening_balance": 0.0,
                "start_date": "2026-12-01",
                "end_date": "2026-12-31",
                "transactions": ws_hdfc.json()["transactions"],
            },
        )
        self.assertEqual(exp_xlsx.status_code, 200)
        self.assertTrue(exp_xlsx.content.startswith(b"PK"))

        exp_zip = self.client.post(
            "/api/credit-card-entries/export-zip",
            json={
                "name": "Credit_Card_Test",
                "opening_balance": 0.0,
                "start_date": "2026-12-01",
                "end_date": "2026-12-31",
                "transactions": ws_hdfc.json()["transactions"],
            },
        )
        self.assertEqual(exp_zip.status_code, 200)
        self.assertTrue(exp_zip.content.startswith(b"PK"))

        # Director has view-only access (200 on GET, 403 on mutations)
        self.client.post(
            "/api/auth/login",
            json={"email": "director@example.com", "password": "DirectorStrongPassword123!"},
        )
        self.assertEqual(self.client.get("/api/credit-cards").status_code, 200)
        self.assertEqual(self.client.get("/api/credit-card-entries").status_code, 200)
        self.assertEqual(self.client.post("/api/credit-cards", json={"name": "Axis"}).status_code, 403)
        self.assertEqual(
            self.client.post(
                "/api/credit-card-entries",
                json={"card_id": c1_id, "date": "2026-12-03", "memo": "Blocked", "payment": 100},
            ).status_code,
            403,
        )
        self.assertEqual(self.client.delete(f"/api/credit-card-entries/{e1_id}").status_code, 403)

        # Manager is blocked from Credit Card Utility
        mgr_login = self.client.post(
            "/api/auth/login",
            json={"email": "ccmgr@example.com", "password": "ManagerStrongPassword123!"},
        )
        self.assertEqual(mgr_login.status_code, 200)
        self.assertEqual(self.client.get("/api/credit-card-entries").status_code, 403)

    def test_vendor_bills_crud_filtering_export_and_rbac(self):
        from backend.auth_service import hash_password

        with database.get_connection() as conn:
            fin_role = conn.execute("SELECT id FROM roles WHERE name='Finance'").fetchone()
            mgr_role = conn.execute("SELECT id FROM roles WHERE name='Manager'").fetchone()
            conn.execute(
                "INSERT INTO users (id, username, email, password_hash, role_id, is_active, created_at, updated_at) "
                "VALUES ('vb-fin', 'VB Fin', 'vbfin@example.com', ?, ?, 1, '2026-11-01T00:00:00Z', '2026-11-01T00:00:00Z')",
                (hash_password("FinanceStrongPassword123!"), fin_role["id"]),
            )
            conn.execute(
                "INSERT INTO users (id, username, email, password_hash, role_id, is_active, created_at, updated_at) "
                "VALUES ('vb-mgr', 'VB Mgr', 'vbmgr@example.com', ?, ?, 1, '2026-11-01T00:00:00Z', '2026-11-01T00:00:00Z')",
                (hash_password("ManagerStrongPassword123!"), mgr_role["id"]),
            )
            conn.commit()

        # Finance logs in and creates two vendor bills
        login_res = self.client.post(
            "/api/auth/login",
            json={"email": "vbfin@example.com", "password": "FinanceStrongPassword123!"},
        )
        self.assertEqual(login_res.status_code, 200)

        b1 = self.client.post(
            "/api/vendor-bills",
            json={
                "date": "2026-12-10",
                "payment_mode": "UPI",
                "amount": 1250.50,
                "vendor_name": "Alpha Supplies",
                "description": "Printer cartridges",
            },
        )
        self.assertEqual(b1.status_code, 200)
        b1_id = b1.json()["id"]

        b2 = self.client.post(
            "/api/vendor-bills",
            json={
                "date": "2026-11-15",
                "payment_mode": "Cash",
                "amount": 500.00,
                "vendor_name": "Beta Services",
                "description": "Courier",
            },
        )
        self.assertEqual(b2.status_code, 200)
        b2_id = b2.json()["id"]

        # Update bill 1
        upd = self.client.put(
            f"/api/vendor-bills/{b1_id}",
            json={
                "date": "2026-12-10",
                "payment_mode": "Credit Card",
                "amount": 1500.00,
                "vendor_name": "Alpha Supplies",
                "description": "Printer cartridges (updated)",
            },
        )
        self.assertEqual(upd.status_code, 200)
        self.assertEqual(upd.json()["payment_mode"], "Credit Card")
        self.assertEqual(upd.json()["amount"], 1500.0)

        # Filter by month & payment_mode
        dec_res = self.client.get("/api/vendor-bills?month=2026-12")
        self.assertEqual(dec_res.status_code, 200)
        self.assertEqual(len(dec_res.json()["bills"]), 1)
        self.assertEqual(dec_res.json()["summary"]["total_amount"], 1500.0)
        self.assertEqual(dec_res.json()["pagination"]["total"], 1)

        cash_res = self.client.get("/api/vendor-bills?payment_mode=Cash")
        self.assertEqual(cash_res.status_code, 200)
        self.assertEqual(len(cash_res.json()["bills"]), 1)
        self.assertEqual(cash_res.json()["bills"][0]["vendor_name"], "Beta Services")

        # Excel export works
        exp = self.client.post(
            "/api/vendor-bills/export",
            json={"bills": dec_res.json()["bills"], "start_date": "2026-12-01", "end_date": "2026-12-31"},
        )
        self.assertEqual(exp.status_code, 200)
        self.assertTrue(exp.content.startswith(b"PK"))

        # ZIP bundle export includes Excel + attachment file
        import base64
        import io
        import zipfile
        bills_with_att = [
            {
                **dec_res.json()["bills"][0],
                "attachment": {
                    "name": "invoice 1.txt",
                    "type": "text/plain",
                    "size": 5,
                    "data": base64.b64encode(b"hello").decode("ascii"),
                },
            }
        ]
        exp_zip = self.client.post(
            "/api/vendor-bills/export-zip",
            json={"bills": bills_with_att, "start_date": "2026-12-01", "end_date": "2026-12-31"},
        )
        self.assertEqual(exp_zip.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(exp_zip.content)) as zf:
            names = zf.namelist()
            self.assertTrue(any(n.endswith(".xlsx") for n in names))
            self.assertIn("attachments/invoice_1.txt", names)
            self.assertEqual(zf.read("attachments/invoice_1.txt"), b"hello")

        # Director has view-only access (200 on GET/export, 403 on mutations)
        self.client.post(
            "/api/auth/login",
            json={"email": "director@example.com", "password": "DirectorStrongPassword123!"},
        )
        self.assertEqual(self.client.get("/api/vendor-bills").status_code, 200)
        self.assertEqual(
            self.client.post(
                "/api/vendor-bills",
                json={"date": "2026-12-12", "payment_mode": "Cash", "amount": 100},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.put(
                f"/api/vendor-bills/{b1_id}",
                json={"date": "2026-12-10", "payment_mode": "Cash", "amount": 100},
            ).status_code,
            403,
        )
        self.assertEqual(self.client.delete(f"/api/vendor-bills/{b1_id}").status_code, 403)
        self.assertEqual(
            self.client.post("/api/vendor-bills/export", json={"bills": []}).status_code,
            200,
        )

        # Manager is blocked completely
        mgr_login = self.client.post(
            "/api/auth/login",
            json={"email": "vbmgr@example.com", "password": "ManagerStrongPassword123!"},
        )
        self.assertEqual(mgr_login.status_code, 200)
        self.assertEqual(self.client.get("/api/vendor-bills").status_code, 403)

        # Finance deletes bill 2
        self.client.post(
            "/api/auth/login",
            json={"email": "vbfin@example.com", "password": "FinanceStrongPassword123!"},
        )
        self.assertEqual(self.client.delete(f"/api/vendor-bills/{b2_id}").status_code, 200)
        self.assertEqual(self.client.get("/api/vendor-bills").json()["pagination"]["total"], 1)

        # Structured invoice fields + auto-calculated GST total (matches screenshot example)
        inv = self.client.post(
            "/api/vendor-bills",
            json={
                "date": "2026-12-21",
                "payment_mode": "Bank Transfer",
                "category": "Business Expense",
                "ledger": "WhatsApp Bulk SMS / Marketing Expense",
                "supplier": "VSN Groups",
                "invoice_no": "VSN1510",
                "invoice_date": "2026-12-21",
                "purpose": "Bulk Virtual WhatsApp Service",
                "subtotal": 432000,
                "cgst_9": 38880,
                "sgst_9": 38880,
            },
        )
        self.assertEqual(inv.status_code, 200)
        inv_json = inv.json()
        self.assertEqual(inv_json["category"], "Business Expense")
        self.assertEqual(inv_json["supplier"], "VSN Groups")
        self.assertEqual(inv_json["invoice_no"], "VSN1510")
        self.assertEqual(inv_json["subtotal"], 432000.0)
        self.assertEqual(inv_json["cgst_9"], 38880.0)
        self.assertEqual(inv_json["sgst_9"], 38880.0)
        self.assertEqual(inv_json["total"], 509760.0)
        self.assertEqual(inv_json["amount"], 509760.0)

        # Search by invoice_no returns the invoice
        srch = self.client.get("/api/vendor-bills?search=VSN1510")
        self.assertEqual(srch.status_code, 200)
        self.assertEqual(len(srch.json()["bills"]), 1)
        self.assertEqual(srch.json()["bills"][0]["total"], 509760.0)
