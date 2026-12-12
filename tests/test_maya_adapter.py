import base64
import io
import json
import logging
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from backend import maya_adapter


class FakeResponse:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return self.body


class MayaAdapterTests(unittest.TestCase):
    def test_create_checkout_uses_public_key_and_checkout_endpoint(self):
        public_key = "pk-test-public"
        with patch.dict("os.environ", {"MAYA_BASE_URL": " https://pg-sandbox.paymaya.com/// ", "MAYA_PUBLIC_KEY": f' "{public_key}" ', "MAYA_SECRET_KEY": "sk-test-secret"}, clear=False), patch.object(
            maya_adapter, "urlopen", return_value=FakeResponse(b'{"checkoutId":"checkout-1"}')
        ) as open_url:
            result = maya_adapter.create_checkout("REF-1", 100, "http://localhost/pay/REF-1/return")
        req = open_url.call_args.args[0]
        self.assertEqual(result["checkoutId"], "checkout-1")
        self.assertEqual(req.full_url, "https://pg-sandbox.paymaya.com/checkout/v1/checkouts")
        self.assertEqual(req.method, "POST")
        self.assertEqual(base64.b64decode(req.get_header("Authorization")[6:]).decode(), public_key + ":")
        self.assertEqual(json.loads(req.data)["totalAmount"], {"value": "100.00", "currency": "PHP"})

    def test_checkout_status_uses_secret_key_and_checkout_endpoint(self):
        secret_key = "sk-test-secret"
        with patch.dict("os.environ", {"MAYA_BASE_URL": "https://pg-sandbox.paymaya.com/", "MAYA_PUBLIC_KEY": "pk-test-public", "MAYA_SECRET_KEY": secret_key}, clear=False), patch.object(
            maya_adapter, "urlopen", return_value=FakeResponse(b'{"paymentStatus":"PAYMENT_SUCCESS"}')
        ) as open_url:
            result = maya_adapter.get_checkout_status("checkout id/1")
        req = open_url.call_args.args[0]
        self.assertEqual(result["paymentStatus"], "PAYMENT_SUCCESS")
        self.assertEqual(req.full_url, "https://pg-sandbox.paymaya.com/checkout/v1/checkouts/checkout%20id%2F1")
        self.assertEqual(req.method, "GET")
        self.assertEqual(base64.b64decode(req.get_header("Authorization")[6:]).decode(), secret_key + ":")

    def test_key_type_swaps_fail_before_network_call(self):
        with patch.dict("os.environ", {"MAYA_PUBLIC_KEY": "sk-wrong", "MAYA_SECRET_KEY": "pk-wrong"}, clear=False), patch.object(maya_adapter, "urlopen") as open_url:
            with self.assertRaisesRegex(maya_adapter.MayaError, "MAYA_PUBLIC_KEY contains the other key type"):
                maya_adapter.create_checkout("REF", 1, "http://localhost")
            with self.assertRaisesRegex(maya_adapter.MayaError, "MAYA_SECRET_KEY contains the other key type"):
                maya_adapter.get_checkout_status("id")
        open_url.assert_not_called()

    def test_403_logs_safe_path_and_returns_maya_error_detail(self):
        body = json.dumps({"error": {"code": "40301", "message": "Checkout lookup is not enabled."}}).encode()
        error = HTTPError("https://pg-sandbox.paymaya.com/checkout/v1/checkouts/id", 403, "Forbidden", {}, io.BytesIO(body))
        secret = "sk-never-log-this"
        with patch.dict("os.environ", {"MAYA_BASE_URL": "https://pg-sandbox.paymaya.com", "MAYA_SECRET_KEY": secret}, clear=False), patch.object(
            maya_adapter, "urlopen", side_effect=error
        ), self.assertLogs(maya_adapter.logger, level=logging.WARNING) as captured:
            with self.assertRaises(maya_adapter.MayaError) as raised:
                maya_adapter.get_checkout_status("id")
        self.assertEqual(raised.exception.status, 403)
        self.assertIn("40301", str(raised.exception))
        self.assertIn("Checkout lookup is not enabled", str(raised.exception))
        log_text = "\n".join(captured.output)
        self.assertIn("status=403", log_text)
        self.assertIn("path=/checkout/v1/checkouts/id", log_text)
        self.assertIn("provider_code=40301", log_text)
        self.assertNotIn(secret, log_text)
        self.assertNotIn("Authorization", log_text)


if __name__ == "__main__":
    unittest.main()
