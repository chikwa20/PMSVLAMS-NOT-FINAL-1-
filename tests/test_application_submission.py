import io
import os
import sqlite3
import tempfile
import unittest
from datetime import date
from unittest.mock import patch

from backend import db_sqlite_backup
from backend.api import core
import backend.app as application


class ApplicationSubmissionTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.database_path = os.path.join(self.temp_dir.name, "market.db")
        self.upload_dir = os.path.join(self.temp_dir.name, "uploads")
        os.makedirs(self.upload_dir)
        conn = self.connect()
        conn.executescript(db_sqlite_backup.SCHEMA)
        db_sqlite_backup.seed_reference_data(conn)
        conn.execute(
            "INSERT INTO users(id,name,username,password,role,status) VALUES('U-1','Test Vendor','vendor-test','hash','vendor','Active')"
        )
        conn.executemany(
            "INSERT INTO users(id,name,username,password,role,status) VALUES(?,?,?,'hash',?,'Active')",
            (
                ("U-2", "Test Administrator", "admin-test", "supervisor"),
                ("U-3", "Test Leasing Officer", "leasing-test", "staff"),
            ),
        )
        conn.execute(
            "INSERT INTO vendors(id,user_id) VALUES('V-1','U-1')"
        )
        conn.execute(
            "INSERT INTO stalls(id,number,section_id,category_id,status) VALUES('S-1','C-01','SEC-002','CAT-000','Available')"
        )
        conn.execute(
            "INSERT INTO business_categories(id,name,is_active) VALUES('CAT-1','Food',1)"
        )
        conn.commit()
        conn.close()
        self.client = application.app.test_client()
        with self.client.session_transaction() as session:
            session["user_id"] = "U-1"

    def connect(self):
        conn = sqlite3.connect(self.database_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def test_selected_map_stall_application_accepts_multipart_form(self):
        original_upload_dir = application.app.config["UPLOAD_FOLDER"]
        application.app.config["UPLOAD_FOLDER"] = self.upload_dir
        start = date.today()
        end = start.replace(year=start.year + 1)
        try:
            with patch.object(core, "get_db", side_effect=self.connect):
                response = self.client.post(
                    "/api/applications",
                    data={
                        "preferredStallId": "S-1",
                        "businessName": "Test Business",
                        "shopType": "CAT-1",
                        "requestedLeaseStart": start.isoformat(),
                        "requestedLeaseEnd": end.isoformat(),
                        "contact": "09123456789",
                        "email": "vendor@example.invalid",
                        "address": "Test address",
                        "validId": (io.BytesIO(b"fake image"), "id.png", "image/png"),
                    },
                    content_type="multipart/form-data",
                )
        finally:
            application.app.config["UPLOAD_FOLDER"] = original_upload_dir

        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
        self.assertTrue(response.is_json)

    def test_admin_and_leasing_officer_can_remove_stall_photos(self):
        conn = self.connect()
        conn.executemany(
            "INSERT INTO stall_photos(id,stall_id,file_path,uploaded_by) VALUES(?,?,?,?)",
            (
                ("SPH-1", "S-1", "admin-photo.jpg", "U-1"),
                ("SPH-2", "S-1", "leasing-photo.jpg", "U-1"),
            ),
        )
        conn.commit()
        conn.close()

        for user_id, photo_id in (("U-2", "SPH-1"), ("U-3", "SPH-2")):
            client = application.app.test_client()
            with client.session_transaction() as session:
                session["user_id"] = user_id
            with patch.object(core, "get_db", side_effect=self.connect):
                response = client.delete(f"/api/stalls/S-1/photos/{photo_id}")
            self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
            self.assertTrue(response.json["data"]["is_archived"])

        with patch.object(core, "get_db", side_effect=self.connect):
            public_photos = self.client.get("/api/public/stalls/S-1/photos")
            hidden_photo = self.client.get("/api/public/stall-photos/SPH-1")
        self.assertEqual(public_photos.json["data"], [])
        self.assertEqual(hidden_photo.status_code, 404)
        conn = self.connect()
        self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
        conn.close()

    def test_vendor_cannot_remove_stall_photos(self):
        conn = self.connect()
        conn.execute(
            "INSERT INTO stall_photos(id,stall_id,file_path,uploaded_by) VALUES('SPH-3','S-1','vendor-test.jpg','U-1')"
        )
        conn.commit()
        conn.close()

        with patch.object(core, "get_db", side_effect=self.connect):
            response = self.client.delete("/api/stalls/S-1/photos/SPH-3")

        self.assertEqual(response.status_code, 403)
        conn = self.connect()
        archived = conn.execute(
            "SELECT is_archived FROM stall_photos WHERE id='SPH-3'"
        ).fetchone()["is_archived"]
        conn.close()
        self.assertEqual(archived, 0)

    def test_existing_stall_photo_table_gets_archive_flag(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute(
            "CREATE TABLE stall_photos(id TEXT PRIMARY KEY, stall_id TEXT NOT NULL, "
            "file_path TEXT NOT NULL, caption TEXT NOT NULL DEFAULT '', "
            "uploaded_by TEXT, created_at TEXT NOT NULL)"
        )
        conn.execute(
            "INSERT INTO stall_photos(id,stall_id,file_path,created_at) "
            "VALUES('SPH-OLD','S-1','old-photo.jpg','2026-01-01')"
        )

        db_sqlite_backup._ensure_stall_photo_archive_model(conn)
        archived = conn.execute(
            "SELECT is_archived FROM stall_photos WHERE id='SPH-OLD'"
        ).fetchone()["is_archived"]

        self.assertEqual(archived, 0)
        conn.close()


if __name__ == "__main__":
    unittest.main()
