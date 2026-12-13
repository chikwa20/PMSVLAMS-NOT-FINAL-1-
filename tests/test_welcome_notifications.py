import io
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from backend import auth, db_sqlite_backup
from backend.api import core
import backend.app as application


class WelcomeNotificationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.database_path = os.path.join(self.temp_dir.name, "test.db")
        self.upload_dir = os.path.join(self.temp_dir.name, "uploads")
        os.makedirs(self.upload_dir)

        conn = self.connect()
        conn.executescript(db_sqlite_backup.SCHEMA)
        conn.executemany(
            "INSERT INTO users(id,name,username,password,role,status) "
            "VALUES(?,?,?,'hash',?,'Active')",
            (
                ("U-001", "Admin", "perezvisor", "supervisor"),
                ("U-002", "Staff", "staff-test", "staff"),
            ),
        )
        conn.commit()
        conn.close()

    def connect(self):
        conn = sqlite3.connect(self.database_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def assert_one_welcome(self, username):
        conn = self.connect()
        user = conn.execute(
            "SELECT id FROM users WHERE username=?", (username,)
        ).fetchone()
        self.assertIsNotNone(user)
        notifications = conn.execute(
            "SELECT type,message,link,is_read FROM notifications WHERE user_id=?",
            (user["id"],),
        ).fetchall()
        conn.close()
        self.assertEqual(
            [tuple(notification) for notification in notifications],
            [("welcome", db_sqlite_backup.WELCOME_NOTIFICATION_MESSAGE, "/portal", 0)],
        )

    def test_self_registered_vendor_gets_welcome_notification(self):
        payload = {
            "name": "New Vendor",
            "username": "new-vendor",
            "contact": "09123456789",
            "password": "test-password-123",
            "confirm": "test-password-123",
        }
        with patch.object(auth, "get_db", side_effect=self.connect):
            response = application.app.test_client().post(
                "/api/auth/register", json=payload
            )

        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        self.assert_one_welcome("new-vendor")

    def test_self_registration_rejects_an_email_used_by_another_account(self):
        conn = self.connect()
        conn.execute(
            "UPDATE users SET email=? WHERE id='U-002'",
            ("Existing@example.invalid",),
        )
        conn.commit()
        conn.close()

        payload = {
            "name": "Duplicate Email",
            "username": "duplicate-email",
            "contact": "09123456789",
            "email": " existing@EXAMPLE.invalid ",
            "password": "test-password-123",
            "confirm": "test-password-123",
        }
        with patch.object(auth, "get_db", side_effect=self.connect):
            response = application.app.test_client().post(
                "/api/auth/register", json=payload
            )

        self.assertEqual(response.status_code, 409)
        self.assertIn("email address is already in use", response.json["error"])
        conn = self.connect()
        self.assertIsNone(
            conn.execute(
                "SELECT id FROM users WHERE username='duplicate-email'"
            ).fetchone()
        )
        conn.close()

    def test_profile_update_rejects_an_email_used_by_another_account(self):
        conn = self.connect()
        conn.execute(
            "UPDATE users SET email=? WHERE id='U-001'",
            ("Existing@example.invalid",),
        )
        conn.commit()
        conn.close()

        client = application.app.test_client()
        with client.session_transaction() as session:
            session["user_id"] = "U-002"
        with patch.object(auth, "get_db", side_effect=self.connect):
            response = client.put(
                "/api/auth/profile",
                json={
                    "name": "Staff",
                    "username": "staff-test",
                    "contact": "09123456789",
                    "email": "existing@EXAMPLE.invalid",
                    "address": "Test address",
                },
            )

        self.assertEqual(response.status_code, 409)
        conn = self.connect()
        self.assertIsNone(
            conn.execute("SELECT email FROM users WHERE id='U-002'").fetchone()["email"]
        )
        conn.close()

    def test_database_rejects_case_and_whitespace_email_duplicates(self):
        conn = self.connect()
        conn.execute(
            "UPDATE users SET email=? WHERE id='U-001'",
            ("Existing@example.invalid",),
        )
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute(
                "UPDATE users SET email=? WHERE id='U-002'",
                (" existing@EXAMPLE.invalid ",),
            )
        conn.rollback()
        conn.close()

    def test_vendor_report_targets_include_unarchived_stalls(self):
        conn = self.connect()
        conn.execute(
            "INSERT INTO sections(id,name,code,sort_order) "
            "VALUES('SEC-TEST','Test Block','T',1)"
        )
        conn.execute(
            "INSERT INTO business_categories(id,name,is_active,sort_order) "
            "VALUES('CAT-TEST','General',1,1)"
        )
        conn.execute(
            "INSERT INTO stalls(id,number,section_id,category_id,length,width,rate,status,"
            "map_x,map_y,is_archived,created_at,updated_at) "
            "VALUES('STL-TEST','T-01','SEC-TEST','CAT-TEST',3,3,100,'Available',"
            "1,1,0,datetime('now'),datetime('now'))"
        )
        conn.commit()
        conn.close()

        client = application.app.test_client()
        with client.session_transaction() as session:
            session["user_id"] = "U-002"
        with patch.object(core, "get_db", side_effect=self.connect):
            response = client.get("/api/vendor-report-targets")

        self.assertEqual(response.status_code, 200)
        stalls = response.json["data"]["stalls"]
        self.assertTrue(any(stall["number"] == "T-01" for stall in stalls))

    def test_admin_created_staff_account_gets_welcome_notification(self):
        client = application.app.test_client()
        with client.session_transaction() as session:
            session["user_id"] = "U-001"

        original_upload_dir = application.app.config["UPLOAD_FOLDER"]
        application.app.config["UPLOAD_FOLDER"] = self.upload_dir
        try:
            with patch.object(core, "get_db", side_effect=self.connect):
                response = client.post(
                    "/api/users",
                    data={
                        "name": "New Staff",
                        "username": "new-staff",
                        "role": "staff",
                        "password": "test-password-123",
                        "confirmPassword": "test-password-123",
                        "contact": "09123456789",
                        "email": "newstaff@example.invalid",
                        "address": "Test address",
                        "validId": (io.BytesIO(b"image"), "id.png"),
                        "papers": (io.BytesIO(b"%PDF-1.7\nstaff appointment papers"), "papers.pdf"),
                    },
                    content_type="multipart/form-data",
                )
                papers_response = client.get(
                    f"/api/users/{response.json['data']['id']}/documents/papers"
                ) if response.status_code == 201 else None
        finally:
            application.app.config["UPLOAD_FOLDER"] = original_upload_dir

        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
        self.assertIsNotNone(papers_response)
        self.assertEqual(papers_response.mimetype, "application/pdf")
        self.assertIn("inline", papers_response.headers["Content-Disposition"])
        papers_response.close()
        self.assert_one_welcome("new-staff")

    def test_admin_cannot_create_staff_account_with_an_existing_email(self):
        conn = self.connect()
        conn.execute(
            "UPDATE users SET email=? WHERE id='U-002'",
            ("Existing@example.invalid",),
        )
        conn.commit()
        conn.close()

        client = application.app.test_client()
        with client.session_transaction() as session:
            session["user_id"] = "U-001"
        with patch.object(core, "get_db", side_effect=self.connect):
            response = client.post(
                "/api/users",
                data={
                    "name": "Duplicate Email Staff",
                    "username": "duplicate-staff",
                    "role": "staff",
                    "password": "test-password-123",
                    "confirmPassword": "test-password-123",
                    "contact": "09123456789",
                    "email": "existing@EXAMPLE.invalid",
                    "address": "Test address",
                    "validId": (io.BytesIO(b"image"), "id.png"),
                    "papers": (io.BytesIO(b"%PDF-1.7\nstaff appointment papers"), "papers.pdf"),
                },
                content_type="multipart/form-data",
            )

        self.assertEqual(response.status_code, 409)
        self.assertIn("email address is already in use", response.json["error"])
        conn = self.connect()
        self.assertIsNone(
            conn.execute(
                "SELECT id FROM users WHERE username='duplicate-staff'"
            ).fetchone()
        )
        conn.close()

    def test_staff_account_papers_must_be_pdf(self):
        client = application.app.test_client()
        with client.session_transaction() as session:
            session["user_id"] = "U-001"

        original_upload_dir = application.app.config["UPLOAD_FOLDER"]
        application.app.config["UPLOAD_FOLDER"] = self.upload_dir
        try:
            with patch.object(core, "get_db", side_effect=self.connect):
                response = client.post(
                    "/api/users",
                    data={
                        "name": "New Staff",
                        "username": "new-staff",
                        "role": "staff",
                        "password": "test-password-123",
                        "confirmPassword": "test-password-123",
                        "contact": "09123456789",
                        "email": "newstaff@example.invalid",
                        "address": "Test address",
                        "validId": (io.BytesIO(b"image"), "id.png"),
                        "papers": (io.BytesIO(b"not a pdf"), "papers.pdf"),
                    },
                    content_type="multipart/form-data",
                )
        finally:
            application.app.config["UPLOAD_FOLDER"] = original_upload_dir

        self.assertEqual(response.status_code, 400)
        self.assertIn("must be a PDF", response.get_data(as_text=True))

    def test_existing_image_papers_open_inline(self):
        client = application.app.test_client()
        with client.session_transaction() as session:
            session["user_id"] = "U-001"

        papers_path = os.path.join(self.upload_dir, "papers.jpg")
        with open(papers_path, "wb") as papers_file:
            papers_file.write(b"legacy image document")
        conn = self.connect()
        conn.execute(
            "INSERT INTO staff_account_documents(user_id,valid_id_path,papers_path,submitted_by) "
            "VALUES('U-002','id.png','papers.jpg','U-001')"
        )
        conn.commit()
        conn.close()

        original_upload_dir = application.app.config["UPLOAD_FOLDER"]
        application.app.config["UPLOAD_FOLDER"] = self.upload_dir
        try:
            with patch.object(core, "get_db", side_effect=self.connect):
                response = client.get("/api/users/U-002/documents/papers")
        finally:
            application.app.config["UPLOAD_FOLDER"] = original_upload_dir

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "image/jpeg")
        self.assertIn("inline", response.headers["Content-Disposition"])
        response.close()


if __name__ == "__main__":
    unittest.main()
