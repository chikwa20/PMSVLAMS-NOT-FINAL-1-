import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from backend import db_sqlite_backup
from backend.api import core
import backend.app as application


class VendorSearchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.database_path = os.path.join(self.temp.name, "market.db")
        conn = self.connect()
        conn.executescript(db_sqlite_backup.SCHEMA)
        db_sqlite_backup.seed_reference_data(conn)
        conn.executemany(
            "INSERT INTO users(id,name,username,email,password,role,status) "
            "VALUES(?,?,?,?, 'hash',?,'Active')",
            (
                ("U-ADMIN", "Admin", "admin-search", "admin@example.invalid", "supervisor"),
                ("U-STAFF", "Leasing", "leasing-search", "leasing@example.invalid", "staff"),
                ("U-COL", "Collector", "collector-search", "collector@example.invalid", "collector"),
                ("U-VENDOR", "Vendor One", "vendor-one", "vendor@example.invalid", "vendor"),
                ("U-OTHER", "Vendor Two", "vendor-two", "other@example.invalid", "vendor"),
            ),
        )
        conn.execute("INSERT INTO collectors(id,user_id) VALUES('CT-1','U-COL')")
        conn.execute("INSERT INTO vendors(id,user_id,shop_type) VALUES('V-1','U-VENDOR','Food')")
        conn.execute("INSERT INTO vendors(id,user_id,shop_type) VALUES('V-2','U-OTHER','Retail')")
        conn.execute(
            "INSERT INTO stalls(id,number,section_id,category_id) "
            "VALUES('S-1','C-01','SEC-002','CAT-000')"
        )
        conn.execute(
            "INSERT INTO stall_applications(id,vendor_id,preferred_stall_id,business_name,shop_type,requirements,status) "
            "VALUES('APP-1','V-1','S-1','Vendor One Market Shop','Food','Initial application','Approved')"
        )
        conn.execute(
            "INSERT INTO lease_contracts(id,vendor_id,stall_id,start_date,end_date,monthly_rate,status,created_by) "
            "VALUES('L-1','V-1','S-1','2026-01-01','2026-12-31',100,'Active','U-ADMIN')"
        )
        conn.execute(
            "INSERT INTO bills(id,vendor_id,stall_id,lease_id,type,period,due_date,amount,reference_no) "
            "VALUES('B-1','V-1','S-1','L-1','Rent','2026-03','2026-03-10',100,'MPM-C01-202603-SEARCH')"
        )
        conn.execute(
            "INSERT INTO payments(id,bill_id,vendor_id,collector_id,lease_id,amount,method,date,status) "
            "VALUES('P-1','B-1','V-1','CT-1','L-1',100,'Cash','2026-03-05','Confirmed')"
        )
        conn.execute(
            "INSERT INTO receipts(id,payment_id,date,time) VALUES('R-1','P-1','2026-03-05','10:00')"
        )
        db_sqlite_backup.auditlog(conn, "U-VENDOR", "Vendor One", "submit_application", "Application", "APP-1", "Submitted application")
        conn.commit()
        conn.close()

    def connect(self):
        conn = sqlite3.connect(self.database_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def client_as(self, user_id):
        client = application.app.test_client()
        with client.session_transaction() as session:
            session["user_id"] = user_id
        return client

    def test_staff_roles_can_search_and_review_vendor_trace(self):
        for user_id in ("U-ADMIN", "U-STAFF", "U-COL"):
            client = self.client_as(user_id)
            with patch.object(core, "get_db", side_effect=self.connect):
                result = client.get("/api/vendor-search?q=Vendor%20One")
                details = client.get("/api/vendor-search/V-1")

            self.assertEqual(result.status_code, 200, result.get_data(as_text=True))
            self.assertEqual([vendor["id"] for vendor in result.json["data"]], ["V-1"])
            self.assertEqual(details.status_code, 200, details.get_data(as_text=True))
            data = details.json["data"]
            self.assertEqual(data["profile"]["name"], "Vendor One")
            self.assertEqual([item["id"] for item in data["applications"]], ["APP-1"])
            self.assertEqual([item["id"] for item in data["leases"]], ["L-1"])
            self.assertEqual([item["id"] for item in data["bills"]], ["B-1"])
            self.assertEqual([item["id"] for item in data["payments"]], ["P-1"])
            self.assertEqual(data["payments"][0]["receipt_no"], "OR-2026-0001")
            self.assertEqual(data["activity"][0]["action"], "submit_application")

    def test_search_matches_business_name_and_rejects_short_queries(self):
        client = self.client_as("U-STAFF")
        with patch.object(core, "get_db", side_effect=self.connect):
            by_business = client.get("/api/vendor-search?q=Market%20Shop")
            no_matches = client.get("/api/vendor-search?q=No%20such%20vendor")
            too_short = client.get("/api/vendor-search?q=V")

        self.assertEqual([vendor["id"] for vendor in by_business.json["data"]], ["V-1"])
        self.assertEqual(no_matches.status_code, 200)
        self.assertEqual(no_matches.json["data"], [])
        self.assertEqual(too_short.status_code, 400)

    def test_search_without_query_returns_vendor_directory(self):
        client = self.client_as("U-STAFF")
        with patch.object(core, "get_db", side_effect=self.connect):
            response = client.get("/api/vendor-search")

        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        self.assertEqual([vendor["id"] for vendor in response.json["data"]], ["V-1", "V-2"])

    def test_vendor_accounts_cannot_use_staff_vendor_search(self):
        client = self.client_as("U-VENDOR")
        with patch.object(core, "get_db", side_effect=self.connect):
            response = client.get("/api/vendor-search?q=Vendor")

        self.assertEqual(response.status_code, 403)


if __name__ == "__main__":
    unittest.main()
