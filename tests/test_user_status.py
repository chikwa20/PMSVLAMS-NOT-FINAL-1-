"""Administrator can change account status and archive accounts separately."""
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from werkzeug.security import generate_password_hash

from backend import auth, db_sqlite_backup
from backend.api import core
import backend.app as application


class UserStatusTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.database_path = os.path.join(self.temp_dir.name, "test.db")
        conn = self.connect()
        conn.executescript(db_sqlite_backup.SCHEMA)
        db_sqlite_backup._ensure_users_status_model(conn)
        conn.execute(
            "INSERT INTO users(id,name,username,email,password,role,contact,address,status,is_archived) "
            "VALUES(?,?,?,?,?,?,?,?,?,0)",
            ("U-ADMIN", "Admin", "admin", "a@test.com", generate_password_hash("admin12345"),
             "supervisor", "09171234567", "Address", "Active"),
        )
        conn.execute(
            "INSERT INTO users(id,name,username,email,password,role,contact,address,status,is_archived) "
            "VALUES(?,?,?,?,?,?,?,?,?,0)",
            ("U-VENDOR", "Vendor One", "vendor1", "v@test.com", generate_password_hash("vendor12345"),
             "vendor", "09171234568", "Address", "Active"),
        )
        conn.execute(
            "INSERT INTO users(id,name,username,email,password,role,contact,address,status,is_archived) "
            "VALUES(?,?,?,?,?,?,?,?,?,0)",
            ("U-STAFF", "Leasing Officer", "leasing1", "l@test.com", generate_password_hash("leasing12345"),
             "staff", "09171234569", "Address", "Active"),
        )
        conn.execute(
            "INSERT INTO vendors(id,shop_type,status,user_id,id_status,updated_by) "
            "VALUES(?,?,?,?,?,?)",
            ("V-1", "General", "Active", "U-VENDOR", "None", "U-ADMIN"),
        )
        conn.commit()
        conn.close()
        self.client = application.app.test_client()

    def connect(self):
        conn = sqlite3.connect(self.database_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def test_admin_can_set_suspended_status(self):
        with self.client.session_transaction() as session:
            session["user_id"] = "U-ADMIN"
        with patch.object(core, "get_db", side_effect=self.connect):
            response = self.client.put("/api/users/U-VENDOR/status", json={"status": "Suspended"})
        self.assertEqual(response.status_code, 200, response.get_json())

        conn = self.connect()
        user = conn.execute("SELECT status,is_archived FROM users WHERE id='U-VENDOR'").fetchone()
        vendor = conn.execute("SELECT status FROM vendors WHERE id='V-1'").fetchone()
        conn.close()
        self.assertEqual(user["status"], "Suspended")
        self.assertEqual(user["is_archived"], 0)
        self.assertEqual(vendor["status"], "Suspended")

        with patch.object(auth, "get_db", side_effect=self.connect):
            blocked = self.client.post(
                "/api/auth/login",
                json={"username": "vendor1", "password": "vendor12345"},
            )
        self.assertEqual(blocked.status_code, 403)
        self.assertIn("suspended", blocked.get_json()["error"].lower())

    def test_admin_and_leasing_officer_can_open_applications_and_people_lists(self):
        for user_id in ("U-ADMIN", "U-STAFF"):
            with self.client.session_transaction() as session:
                session["user_id"] = user_id
            with patch.object(core, "get_db", side_effect=self.connect):
                applications = self.client.get("/api/applications")
                people = self.client.get("/api/users")
                vendors = self.client.get("/api/vendors")

            self.assertEqual(applications.status_code, 200, applications.get_json())
            self.assertEqual(people.status_code, 200, people.get_json())
            self.assertEqual(vendors.status_code, 200, vendors.get_json())

    def test_archive_does_not_change_status(self):
        with self.client.session_transaction() as session:
            session["user_id"] = "U-ADMIN"
        with patch.object(core, "get_db", side_effect=self.connect):
            self.client.put("/api/users/U-VENDOR/status", json={"status": "Suspended"})
            archive = self.client.put("/api/users/U-VENDOR/archive", json={"archived": True})
        self.assertEqual(archive.status_code, 200, archive.get_json())

        conn = self.connect()
        user = conn.execute("SELECT status,is_archived FROM users WHERE id='U-VENDOR'").fetchone()
        conn.close()
        self.assertEqual(user["status"], "Suspended")
        self.assertEqual(user["is_archived"], 1)

        with patch.object(auth, "get_db", side_effect=self.connect):
            blocked = self.client.post(
                "/api/auth/login",
                json={"username": "vendor1", "password": "vendor12345"},
            )
        self.assertEqual(blocked.status_code, 403)
        self.assertIn("archived", blocked.get_json()["error"].lower())

    def test_bulk_status_and_restore_archive(self):
        with self.client.session_transaction() as session:
            session["user_id"] = "U-ADMIN"
        with patch.object(core, "get_db", side_effect=self.connect):
            status = self.client.post("/api/users/status", json={"ids": ["U-VENDOR"], "status": "Inactive"})
            archive = self.client.post("/api/users/archive", json={"ids": ["U-VENDOR"], "archived": True})
            restore = self.client.post("/api/users/archive", json={"ids": ["U-VENDOR"], "archived": False})
        self.assertEqual(status.status_code, 200, status.get_json())
        self.assertEqual(archive.status_code, 200, archive.get_json())
        self.assertEqual(restore.status_code, 200, restore.get_json())

        conn = self.connect()
        user = conn.execute("SELECT status,is_archived FROM users WHERE id='U-VENDOR'").fetchone()
        conn.close()
        self.assertEqual(user["status"], "Inactive")
        self.assertEqual(user["is_archived"], 0)

    def test_admin_cannot_change_own_status(self):
        with self.client.session_transaction() as session:
            session["user_id"] = "U-ADMIN"
        with patch.object(core, "get_db", side_effect=self.connect):
            response = self.client.put("/api/users/U-ADMIN/status", json={"status": "Suspended"})
        self.assertEqual(response.status_code, 409)


if __name__ == "__main__":
    unittest.main()
