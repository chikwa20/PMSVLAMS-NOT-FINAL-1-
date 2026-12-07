import os
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import Mock, patch

from backend import db
import backend.app as application


class DeploymentResetTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(db.SCHEMA)
        self._insert_test_data()

    def tearDown(self):
        self.conn.close()

    def _insert_test_data(self):
        users = (
            ("U-001", "Admin", "perezvisor", "supervisor"),
            ("U-002", "Vendor", "vendor-test", "vendor"),
            ("U-003", "Staff", "staff-test", "staff"),
        )
        for user_id, name, username, role in users:
            self.conn.execute(
                "INSERT INTO users(id,name,username,password,role) VALUES(?,?,?,'hash',?)",
                (user_id, name, username, role),
            )

        self.conn.execute(
            "INSERT INTO stalls(id,number,section,length,width,rate,status,map_x,map_y,created_at,updated_at) "
            "VALUES('STL-001','W-01','West Block',3,4,125,'Occupied',69,169,'created','updated')"
        )
        self.conn.execute(
            "INSERT INTO vendors(id,name,stall_id,status,user_id) "
            "VALUES('VND-001','Test Vendor','STL-001','Active','U-002')"
        )
        self.conn.execute("UPDATE stalls SET vendor_id='VND-001' WHERE id='STL-001'")
        self.conn.execute(
            "INSERT INTO collectors(id,name,user_id) VALUES('COL-001','Test Collector','U-003')"
        )
        self.conn.execute(
            "INSERT INTO staff_account_documents(user_id,valid_id_path,papers_path,submitted_by) "
            "VALUES('U-003','id.png','papers.pdf','U-001')"
        )
        self.conn.execute(
            "INSERT INTO lease_contracts(id,vendor_id,stall_id,start_date,end_date,created_by) "
            "VALUES('LSE-001','VND-001','STL-001','2026-01-01','2026-12-31','U-003')"
        )
        self.conn.execute(
            "INSERT INTO stall_applications(id,vendor_id,preferred_stall_id,business_name,shop_type,reviewed_by) "
            "VALUES('APP-001','VND-001','STL-001','Test Shop','Dry goods','U-003')"
        )
        self.conn.execute(
            "INSERT INTO stall_status_history(id,stall_id,new_status,changed_by) "
            "VALUES('STH-001','STL-001','Occupied','U-003')"
        )
        self.conn.execute(
            "INSERT INTO bills(id,vendor_id,stall_id,type,period,due_date) "
            "VALUES('BIL-001','VND-001','STL-001','Rent','2026-01','2026-01-31')"
        )
        self.conn.execute(
            "INSERT INTO payments(id,bill_id,vendor_id,collector_id,amount,method,date) "
            "VALUES('PAY-001','BIL-001','VND-001','COL-001',125,'Cash','2026-01-01')"
        )
        self.conn.execute(
            "INSERT INTO receipts(id,payment_id,receipt_no,date) "
            "VALUES('RCP-001','PAY-001','REC-001','2026-01-01')"
        )
        self.conn.execute(
            "INSERT INTO utility_bills(id,type,vendor_id,period,due_date) "
            "VALUES('UTL-001','Water','VND-001','2026-01','2026-01-31')"
        )
        self.conn.execute(
            "INSERT INTO violations(id,vendor_id,type,date) "
            "VALUES('VIO-001','VND-001','Test','2026-01-01')"
        )
        self.conn.execute(
            "INSERT INTO vendor_id_submissions(id,vendor_id,user_id) "
            "VALUES('IDS-001','VND-001','U-002')"
        )
        self.conn.execute(
            "INSERT INTO vendor_reports(id,vendor_id,stall_id,title,category) "
            "VALUES('VRP-001','VND-001','STL-001','Test report','Other')"
        )
        self.conn.execute(
            "INSERT INTO daily_collection_reports(id,date,collector_id) "
            "VALUES('DCR-001','2026-01-01','COL-001')"
        )
        self.conn.execute(
            "INSERT INTO notifications(id,user_id,message) VALUES('NTF-001','U-001','Old admin notice')"
        )
        self.conn.execute(
            "INSERT INTO notifications(id,user_id,message) VALUES('NTF-002','U-002','Vendor notice')"
        )
        self.conn.execute(
            "INSERT INTO audit_logs(id,action) VALUES('AUD-001','test')"
        )
        self.conn.execute(
            "INSERT INTO utility_rates(id,type,rate,unit,effective_date,set_by) "
            "VALUES('RATE-001','Water',1.25,'m3','2026-01-01','U-003')"
        )
        self.conn.execute(
            "INSERT INTO business_categories(id,name) VALUES('CAT-001','Dry goods')"
        )
        self.conn.execute(
            "INSERT INTO violation_types(id,name) VALUES('VT-001','Test violation')"
        )
        self.conn.commit()

    def test_reset_preserves_stalls_admin_and_reference_data(self):
        with tempfile.TemporaryDirectory() as upload_dir:
            upload_path = os.path.join(upload_dir, "test-id.png")
            with open(upload_path, "wb") as upload:
                upload.write(b"test upload")

            result = db.reset_deployment_data(self.conn, upload_dir)

            self.assertEqual(result["stalls_preserved"], 1)
            self.assertEqual(result["uploads_removed"], 1)
            self.assertFalse(os.path.exists(upload_path))

        self.assertEqual(
            [tuple(row) for row in self.conn.execute(
                "SELECT id,username,role,status FROM users"
            )],
            [("U-001", "perezvisor", "supervisor", "Active")],
        )
        self.assertEqual(
            tuple(self.conn.execute(
                "SELECT id,number,section,length,width,rate,status,vendor_id,map_x,map_y,created_at "
                "FROM stalls"
            ).fetchone()),
            ("STL-001", "W-01", "West Block", 3, 4, 125, "Available", None, 69, 169, "created"),
        )
        self.assertEqual(
            [tuple(row) for row in self.conn.execute(
                "SELECT user_id,type,message,link,is_read FROM notifications"
            )],
            [(
                "U-001",
                "welcome",
                "Welcome to the Minglanilla Public Market management portal.",
                "/portal",
                0,
            )],
        )
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM vendors").fetchone()[0], 0
        )
        for table in db.RESET_DELETE_TABLES:
            if table != "notifications":
                self.assertEqual(
                    self.conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0],
                    0,
                    table,
                )
        self.assertEqual(
            tuple(self.conn.execute(
                "SELECT rate,set_by FROM utility_rates WHERE id='RATE-001'"
            ).fetchone()),
            (1.25, None),
        )
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM business_categories").fetchone()[0], 1
        )
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM violation_types").fetchone()[0], 1
        )
        self.assertFalse(self.conn.execute("PRAGMA foreign_key_check").fetchall())
        self.assertTrue(self.conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='trigger' AND name='prevent_delete_users'"
        ).fetchone())
        self.assertTrue(self.conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='trigger' AND name='prevent_delete_vendors'"
        ).fetchone())

    def test_reset_command_cancels_without_changing_data(self):
        connection = Mock()
        preview = {
            "admin": {"name": "Admin", "username": "perezvisor"},
            "record_counts": {"vendors": 1},
            "stall_count": 1,
            "upload_count": 0,
            "rate_attributions": 0,
        }
        with tempfile.NamedTemporaryFile() as database:
            with (
                patch.object(application, "DB_PATH", database.name),
                patch.object(application, "get_db", return_value=connection),
                patch.object(application, "deployment_reset_preview", return_value=preview),
                patch.object(application, "reset_deployment_data") as reset,
                patch("builtins.input", return_value="cancel"),
                redirect_stdout(StringIO()),
            ):
                application.resetD()

        reset.assert_not_called()
        connection.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
