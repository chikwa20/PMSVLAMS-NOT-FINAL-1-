import io
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from backend import auth, db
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
        conn.executescript(db.SCHEMA)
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
            [("welcome", db.WELCOME_NOTIFICATION_MESSAGE, "/portal", 0)],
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
                        "contact": "09123456789",
                        "email": "newstaff@example.invalid",
                        "address": "Test address",
                        "validId": (io.BytesIO(b"image"), "id.png"),
                        "papers": (io.BytesIO(b"document"), "papers.pdf"),
                    },
                    content_type="multipart/form-data",
                )
        finally:
            application.app.config["UPLOAD_FOLDER"] = original_upload_dir

        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
        self.assert_one_welcome("new-staff")


if __name__ == "__main__":
    unittest.main()
