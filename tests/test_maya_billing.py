import os
import sqlite3
import tempfile
import unittest
from datetime import date
from unittest.mock import patch

from backend import db_sqlite_backup
from backend.api import core


class MayaBillingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = os.path.join(self.temp.name, "market.db")
        conn = self.connect()
        conn.executescript(db_sqlite_backup.SCHEMA)
        db_sqlite_backup.seed_reference_data(conn)
        conn.execute("INSERT INTO users(id,name,username,password,role) VALUES('U-1','Vendor','vendor','hash','vendor')")
        conn.execute("INSERT INTO stalls(id,number,section_id,category_id) VALUES('S-1','C-01','SEC-002','CAT-000')")
        conn.execute("INSERT INTO vendors(id,user_id) VALUES('V-1','U-1')")
        conn.execute("INSERT INTO bills(id,vendor_id,stall_id,type,period,due_date,amount,reference_no,checkout_id,checkout_status) VALUES('B-1','V-1','S-1','Rent','2026-12','2027-01-10',100,'MPM-C01-202612-ABC12345','maya-checkout','pending')")
        conn.commit()
        conn.close()

    def connect(self):
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def test_successful_payment_creates_only_one_payment_and_receipt(self):
        conn = self.connect()
        bill = core._bill_by_reference(conn, "MPM-C01-202612-ABC12345")
        first = core._record_checkout_success(conn, bill)
        bill = core._bill_by_reference(conn, "MPM-C01-202612-ABC12345")
        second = core._record_checkout_success(conn, bill)
        self.assertEqual(first, second)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM payments WHERE bill_id='B-1'").fetchone()[0], 1)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM receipt_details WHERE bill_id='B-1'").fetchone()[0], 1)
        self.assertEqual(conn.execute("SELECT payment_status FROM bill_balances WHERE bill_id='B-1'").fetchone()[0], "paid")
        conn.close()

    def test_maya_amount_mismatch_does_not_mark_bill_paid(self):
        response = {"status": "PAYMENT_SUCCESS", "amount": 99.00, "currency": "PHP", "requestReferenceNumber": "MPM-C01-202612-ABC12345"}
        with patch.object(core, "get_db", side_effect=self.connect), patch.object(core.maya_adapter, "get_checkout_status", return_value=response):
            result, error, status = core._verify_bill_payment("MPM-C01-202612-ABC12345")
        self.assertIsNone(result)
        self.assertIn("locked at", error)
        self.assertEqual(status, 409)
        conn = self.connect()
        self.assertEqual(conn.execute("SELECT payment_status FROM bill_balances WHERE bill_id='B-1'").fetchone()[0], "pending")
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM payments WHERE bill_id='B-1'").fetchone()[0], 0)
        conn.close()

    def test_vendor_status_check_automatically_confirms_maya_payment(self):
        client = __import__("backend.app", fromlist=["app"]).app.test_client()
        with client.session_transaction() as session:
            session["user_id"] = "U-1"
        maya_result = {
            "paymentStatus": "PAYMENT_SUCCESS",
            "totalAmount": {"value": "100.00", "currency": "PHP"},
            "requestReferenceNumber": "MPM-C01-202612-ABC12345",
        }
        with patch.object(core, "get_db", side_effect=self.connect), patch.object(
            core.maya_adapter, "get_checkout_status", return_value=maya_result
        ):
            response = client.post("/api/bills/MPM-C01-202612-ABC12345/verify")

        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        self.assertEqual(response.json["data"]["payment_status"], "paid")
        conn = self.connect()
        self.assertEqual(conn.execute("SELECT payment_status FROM bill_balances WHERE bill_id='B-1'").fetchone()[0], "paid")
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM payments WHERE bill_id='B-1'").fetchone()[0], 1)
        conn.close()

    def test_checkout_amount_object_shape_is_read_and_verified(self):
        response = {
            "paymentStatus": "PAYMENT_SUCCESS",
            "amount": {"value": "100.00", "currency": "PHP"},
            "requestReferenceNumber": "MPM-C01-202612-ABC12345",
        }
        with patch.object(core, "get_db", side_effect=self.connect), patch.object(
            core.maya_adapter, "get_checkout_status", return_value=response
        ):
            result, error, status = core._verify_bill_payment("MPM-C01-202612-ABC12345")
        self.assertIsNone(error)
        self.assertEqual(status, 200)
        self.assertEqual(result["payment_status"], "paid")

    def test_total_amount_accepts_float_integer_and_whitespace_string(self):
        for value in (100.0, 100, " 100.00 "):
            with self.subTest(value=value):
                response = {
                    "paymentStatus": "PAYMENT_SUCCESS",
                    "totalAmount": {"value": value, "currency": " php "},
                    "requestReferenceNumber": "MPM-C01-202612-ABC12345",
                }
                with patch.object(core, "get_db", side_effect=self.connect), patch.object(
                    core.maya_adapter, "get_checkout_status", return_value=response
                ):
                    result, error, status = core._verify_bill_payment("MPM-C01-202612-ABC12345")
                self.assertIsNone(error)
                self.assertEqual(status, 200)
                self.assertEqual(result["payment_status"], "paid")
                conn = self.connect()
                conn.execute("DROP TRIGGER IF EXISTS prevent_delete_receipts")
                conn.execute("DROP TRIGGER IF EXISTS prevent_delete_payments")
                conn.execute("UPDATE bills SET checkout_status='pending' WHERE id='B-1'")
                conn.execute("DELETE FROM receipts")
                conn.execute("DELETE FROM payments")
                conn.commit()
                conn.close()

    def test_top_level_amount_string_and_currency_are_supported(self):
        response = {
            "status": "PAYMENT_SUCCESS",
            "amount": "100.00",
            "currency": "PHP",
            "requestReferenceNumber": "MPM-C01-202612-ABC12345",
        }
        with patch.object(core, "get_db", side_effect=self.connect), patch.object(
            core.maya_adapter, "get_checkout_status", return_value=response
        ):
            result, error, status = core._verify_bill_payment("MPM-C01-202612-ABC12345")
        self.assertIsNone(error)
        self.assertEqual(status, 200)
        self.assertEqual(result["payment_status"], "paid")

    def test_payment_lookup_list_selects_matching_success(self):
        reference = "MPM-C01-202612-ABC12345"
        response = [
            {"paymentStatus": "PAYMENT_FAILED", "requestReferenceNumber": reference,
             "totalAmount": {"value": "100.00", "currency": "PHP"}},
            {"paymentStatus": "PAYMENT_SUCCESS", "requestReferenceNumber": reference,
             "totalAmount": {"value": "100.00", "currency": "PHP"}},
        ]
        with patch.object(core, "get_db", side_effect=self.connect), patch.object(
            core.maya_adapter, "get_checkout_status", return_value=response
        ):
            result, error, status = core._verify_bill_payment(reference)
        self.assertIsNone(error)
        self.assertEqual(status, 200)
        self.assertEqual(result["payment_status"], "paid")

    def test_payment_return_route_verifies_automatically_and_refresh_is_idempotent(self):
        client = __import__("backend.app", fromlist=["app"]).app.test_client()
        maya_result = {
            "paymentStatus": "PAYMENT_SUCCESS",
            "totalAmount": {"value": "100.00", "currency": "PHP"},
            "requestReferenceNumber": "MPM-C01-202612-ABC12345",
        }
        with patch.object(core, "get_db", side_effect=self.connect), patch.object(
            core.maya_adapter, "get_checkout_status", return_value=maya_result
        ) as verify:
            response = client.get("/pay/MPM-C01-202612-ABC12345/return")
            receipt_page = response.get_data(as_text=True)
            second = client.get("/pay/MPM-C01-202612-ABC12345/return")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Official receipt", receipt_page)
        self.assertEqual(second.status_code, 200)
        verify.assert_called_once_with("maya-checkout")
        conn = self.connect()
        bill = conn.execute(
            "SELECT bb.payment_status,bb.paid_at,bb.receipt_no FROM bills b JOIN bill_balances bb ON bb.bill_id=b.id WHERE b.id='B-1'"
        ).fetchone()
        self.assertEqual(bill["payment_status"], "paid")
        self.assertTrue(bill["paid_at"])
        self.assertTrue(bill["receipt_no"])
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM payments WHERE bill_id='B-1'").fetchone()[0], 1)
        conn.close()

    def test_bill_page_aligns_payment_actions_in_one_group(self):
        client = __import__("backend.app", fromlist=["app"]).app.test_client()
        with patch.object(core, "get_db", side_effect=self.connect):
            response = client.get("/pay/MPM-C01-202612-ABC12345")

        page = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        start = page.index('<div class="pay-page-actions">')
        end = page.index("</div>", start)
        actions = page[start:end]
        self.assertIn('<button id="pay" type="button">Pay with Maya</button>', actions)
        self.assertIn('<a class="back-link" href="/portal?view=billing">Back to my bills</a>', actions)

    def test_maya_403_surfaces_provider_error_and_keeps_bill_unpaid(self):
        client = __import__("backend.app", fromlist=["app"]).app.test_client()
        with patch.object(core, "get_db", side_effect=self.connect), patch.object(
            core.maya_adapter, "get_checkout_status",
            side_effect=core.maya_adapter.MayaError("Maya denied GET checkout lookup. Maya error 40301: Checkout lookup is not enabled.", status=403, code="40301"),
        ):
            response = client.get("/pay/MPM-C01-202612-ABC12345/return")
        self.assertEqual(response.status_code, 200)
        self.assertIn("40301", response.get_data(as_text=True))
        self.assertIn("Checkout lookup is not enabled", response.get_data(as_text=True))
        conn = self.connect()
        self.assertEqual(conn.execute("SELECT payment_status FROM bill_balances WHERE bill_id='B-1'").fetchone()[0], "pending")
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM payments WHERE bill_id='B-1'").fetchone()[0], 0)
        conn.close()

    def test_collector_approves_only_maya_verified_payment(self):
        conn = self.connect()
        conn.execute("INSERT INTO users(id,name,username,password,role) VALUES('U-2','Collector','collector','hash','collector')")
        conn.execute("INSERT INTO collectors(id,user_id) VALUES('CL-1','U-2')")
        conn.commit()
        conn.close()
        client = __import__("backend.app", fromlist=["app"]).app.test_client()
        with client.session_transaction() as session:
            session["user_id"] = "U-2"
        maya_result = {
            "paymentStatus": "PAYMENT_SUCCESS",
            "totalAmount": {"value": "100.00", "currency": "PHP"},
            "requestReferenceNumber": "MPM-C01-202612-ABC12345",
        }
        with patch.object(core, "get_db", side_effect=self.connect), patch.object(
            core.maya_adapter, "get_checkout_status", return_value=maya_result
        ):
            response = client.post("/api/collector/bills/MPM-C01-202612-ABC12345/confirm-maya")

        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        self.assertEqual(response.json["data"]["payment_status"], "paid")
        conn = self.connect()
        self.assertEqual(conn.execute("SELECT payment_status FROM bill_balances WHERE bill_id='B-1'").fetchone()[0], "paid")
        self.assertIsNone(conn.execute("SELECT collector_id FROM payments WHERE bill_id='B-1'").fetchone()[0])
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM receipt_details WHERE bill_id='B-1'").fetchone()[0], 1)
        conn.close()

    def test_vendor_checkout_uses_server_bill_amount(self):
        # This test covers creating the first checkout for an unpaid bill.
        # The shared fixture starts with an existing pending checkout.
        conn = self.connect()
        conn.execute("UPDATE bills SET checkout_id=NULL,checkout_status='unpaid' WHERE id='B-1'")
        conn.commit()
        conn.close()
        client = __import__("backend.app", fromlist=["app"]).app.test_client()
        with client.session_transaction() as session:
            session["user_id"] = "U-1"
        with patch.object(core, "get_db", side_effect=self.connect), patch.object(
            core.maya_adapter, "create_checkout", return_value={"checkoutId": "maya-checkout-2", "redirectUrl": "https://maya.invalid/checkout"}
        ) as create_checkout:
            response = client.post("/api/bills/MPM-C01-202612-ABC12345/checkout", json={"amount": 0.01})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        create_checkout.assert_called_once()
        self.assertEqual(create_checkout.call_args.args[1], 100.0)
        conn = self.connect()
        self.assertEqual(conn.execute("SELECT checkout_id FROM bills WHERE id='B-1'").fetchone()[0], "maya-checkout-2")
        conn.close()

    def test_collector_qr_route_returns_offline_svg(self):
        conn = self.connect()
        conn.execute("INSERT INTO users(id,name,username,password,role) VALUES('U-2','Collector','collector','hash','collector')")
        conn.execute("INSERT INTO collectors(id,user_id) VALUES('CL-1','U-2')")
        conn.commit()
        conn.close()
        client = __import__("backend.app", fromlist=["app"]).app.test_client()
        with client.session_transaction() as session:
            session["user_id"] = "U-2"

        with patch.object(core, "get_db", side_effect=self.connect):
            response = client.get("/api/collector/bills/MPM-C01-202612-ABC12345/qr.svg")

        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        self.assertEqual(response.mimetype, "image/svg+xml")
        self.assertIn(b"<svg", response.data)

    def test_new_lease_gets_bill_even_if_previous_vendor_has_bill_for_stall_month(self):
        start = date.today()
        end = start.replace(year=start.year + 1)
        conn = self.connect()
        conn.execute("INSERT INTO users(id,name,username,password,role) VALUES('U-2','New Vendor','vendor-two','hash','vendor')")
        conn.execute("INSERT INTO vendors(id,user_id) VALUES('V-2','U-2')")
        conn.execute(
            "INSERT INTO lease_contracts(id,vendor_id,stall_id,start_date,end_date,monthly_rate,status) VALUES(?,?,?,?,?,100,'Active')",
            ("L-NEW", "V-2", "S-1", start.isoformat(), end.isoformat()),
        )
        conn.execute("INSERT INTO payments(id,bill_id,vendor_id,amount,method,date,status) VALUES('PAY-B1','B-1','V-1',100,'Cash','2026-12-10','Confirmed')")
        conn.commit()
        conn.close()

        with patch.object(core, "get_db", side_effect=self.connect):
            core.run_scheduled_automations()

        conn = self.connect()
        bill = conn.execute("SELECT vendor_id,lease_id,period,amount FROM bills WHERE lease_id='L-NEW' AND type='Rent'").fetchone()
        self.assertIsNotNone(bill)
        self.assertEqual(tuple(bill), ("V-2", "L-NEW", start.strftime("%Y-%m"), 100.0))
        conn.close()

    def test_successful_maya_advance_checkout_adds_credit_and_receipt(self):
        conn = self.connect()
        conn.execute(
            "INSERT INTO lease_contracts(id,vendor_id,stall_id,start_date,end_date,monthly_rate,status) "
            "VALUES('L-1','V-1','S-1','2026-01-10','2027-12-10',100,'Active')"
        )
        conn.execute(
            "INSERT INTO payments(id,vendor_id,lease_id,amount,method,ref,date,advance_period,status,checkout_id) "
            "VALUES('PAY-1','V-1','L-1',100,'Maya Checkout','MPM-ADV-PAY-1','2026-12-10','2027-01','Pending','advance-checkout')"
        )
        conn.commit()
        conn.close()

        client = __import__("backend.app", fromlist=["app"]).app.test_client()
        with client.session_transaction() as session:
            session["user_id"] = "U-1"
        maya_result = {
            "paymentStatus": "PAYMENT_SUCCESS",
            "totalAmount": {"value": "100.00", "currency": "PHP"},
            "requestReferenceNumber": "MPM-ADV-PAY-1",
        }
        with patch.object(core, "get_db", side_effect=self.connect), patch.object(
            core.maya_adapter, "get_checkout_status", return_value=maya_result
        ):
            vendor_response = client.post("/api/advance-payment-requests/PAY-1/verify")

        self.assertEqual(vendor_response.status_code, 200, vendor_response.get_data(as_text=True))
        self.assertEqual(vendor_response.json["data"]["payment_status"], "paid")
        conn = self.connect()
        try:
            self.assertEqual(conn.execute("SELECT status FROM payments WHERE id='PAY-1'").fetchone()[0], "Confirmed")
            self.assertEqual(conn.execute("SELECT amount, remaining FROM advance_credit_balances WHERE payment_id='PAY-1'").fetchone()[:], (100, 0.0))
            self.assertEqual(conn.execute("SELECT status FROM bill_balances ORDER BY bill_id LIMIT 1").fetchone()[0], "Paid")
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM receipts WHERE payment_id='PAY-1'").fetchone()[0], 1)
        finally:
            conn.close()

    def test_multi_month_advance_creates_paid_future_rent_bills(self):
        conn = self.connect()
        conn.execute(
            "INSERT INTO lease_contracts(id,vendor_id,stall_id,start_date,end_date,monthly_rate,status) "
            "VALUES('L-1','V-1','S-1','2026-12-11','2027-12-11',101,'Active')"
        )
        conn.execute(
            "UPDATE bills SET lease_id='L-1',period='2026-12',due_date='2027-01-11',amount=101,rent_start='2026-12-11',rent_end='2027-01-11' WHERE id='B-1'"
        )
        conn.execute(
            "INSERT INTO payments(id,vendor_id,lease_id,amount,method,ref,date,advance_period,status,checkout_id) "
            "VALUES('PAY-2','V-1','L-1',350,'Maya Checkout','MPM-ADV-PAY-2','2026-12-11','2027-06','Pending','advance-multi')"
        )
        conn.commit()
        conn.close()

        client = __import__("backend.app", fromlist=["app"]).app.test_client()
        with client.session_transaction() as session:
            session["user_id"] = "U-1"
        maya_result = {
            "paymentStatus": "PAYMENT_SUCCESS",
            "totalAmount": {"value": "350.00", "currency": "PHP"},
            "requestReferenceNumber": "MPM-ADV-PAY-2",
        }
        with patch.object(core, "get_db", side_effect=self.connect), patch.object(
            core.maya_adapter, "get_checkout_status", return_value=maya_result
        ):
            vendor_response = client.post("/api/advance-payment-requests/PAY-2/verify")

        self.assertEqual(vendor_response.status_code, 200, vendor_response.get_data(as_text=True))
        conn = self.connect()
        try:
            bills = conn.execute(
                "SELECT b.period, bb.status, b.amount, bb.paid FROM bills b JOIN bill_balances bb ON bb.bill_id=b.id ORDER BY b.period ASC"
            ).fetchall()
            # 350 covers 2026-12 (101), 2027-01 (101), 2027-02 (101) = 303, leaving 47 remaining credit
            self.assertEqual([(r[0], r[1], r[2], r[3]) for r in bills], [
                ("2026-12", "Paid", 101.0, 101.0),
                ("2027-01", "Paid", 101.0, 101.0),
                ("2027-02", "Paid", 101.0, 101.0),
            ])
            remaining = conn.execute("SELECT remaining FROM advance_credit_balances WHERE payment_id='PAY-2'").fetchone()[0]
            self.assertAlmostEqual(remaining, 47.0, places=2)
        finally:
            conn.close()

    def test_lease_renewal_approval_does_not_create_future_bill(self):
        conn = self.connect()
        try:
            conn.execute(
                "INSERT INTO users(id,username,name,email,role,password,status) VALUES('U-ADM','admin_test','Admin','admin@example.com','supervisor','x','Active')"
            )
            conn.execute(
                "INSERT INTO lease_contracts(id,vendor_id,stall_id,start_date,end_date,monthly_rate,status) "
                "VALUES('L-1','V-1','S-1','2026-12-11','2027-12-11',101,'Active')"
            )
            conn.execute(
                "UPDATE bills SET lease_id='L-1',period='2026-12',due_date='2027-01-11',amount=101,rent_start='2026-12-11',rent_end='2027-01-11' WHERE id='B-1'"
            )
            conn.execute(
                "INSERT INTO lease_renewal_requests(id,lease_id,start_date,end_date,monthly_rate,status) "
                "VALUES('LRR-1','L-1','2027-12-12','2028-12-11',101,'Requested')"
            )
            conn.commit()
        finally:
            conn.close()

        client = __import__("backend.app", fromlist=["app"]).app.test_client()
        with client.session_transaction() as session:
            session["user_id"] = "U-ADM"
        with patch.object(core, "get_db", side_effect=self.connect):
            res = client.post(
                "/api/leases/L-1/renewal",
                json={"decision": "Approved", "startDate": "2027-12-12", "endDate": "2028-12-11", "monthlyRate": 101},
            )
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        conn = self.connect()
        try:
            periods = [r[0] for r in conn.execute("SELECT period FROM bills ORDER BY period").fetchall()]
            self.assertEqual(periods, ["2026-12"])
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
