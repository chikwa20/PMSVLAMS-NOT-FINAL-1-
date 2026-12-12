"""Server-only Maya Checkout adapter. Secrets are read from the environment."""
import base64
import json
import logging
import os
from urllib.parse import quote, urlsplit
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


logger = logging.getLogger(__name__)
DEFAULT_BASE_URL = "https://pg-sandbox.paymaya.com"


class MayaError(RuntimeError):
    def __init__(self, message, status=None, code=None):
        super().__init__(message)
        self.status = status
        self.code = code


def _clean(value):
    """Trim whitespace and matching/surrounding quotes from config values."""
    value = str(value or "").strip()
    while len(value) >= 2 and value[0] in "\"'" and value[-1] in "\"'":
        value = value[1:-1].strip()
    return value


def _base_url():
    base = _clean(os.getenv("MAYA_BASE_URL")) or DEFAULT_BASE_URL
    base = base.rstrip("/")
    parsed = urlsplit(base)
    if parsed.scheme != "https" or not parsed.netloc:
        raise MayaError("MAYA_BASE_URL must be a valid HTTPS Maya API host.")
    return base


def _key_for(method):
    name = "MAYA_PUBLIC_KEY" if method == "POST" else "MAYA_SECRET_KEY"
    expected = "pk-" if method == "POST" else "sk-"
    other = "sk-" if method == "POST" else "pk-"
    key = _clean(os.getenv(name))
    if not key:
        raise MayaError(f"Maya configuration error: {name} is missing.")
    if key.startswith(other):
        raise MayaError(f"Maya configuration error: {name} contains the other key type; use {expected} credentials for this request.")
    if not key.startswith(expected):
        raise MayaError(f"Maya configuration error: {name} must start with {expected}.")
    return key


def _provider_error(body):
    try:
        parsed = json.loads(body.decode("utf-8", errors="replace"))
    except (ValueError, AttributeError):
        parsed = {}
    if not isinstance(parsed, dict):
        return None, None
    code = parsed.get("code") or parsed.get("errorCode")
    message = parsed.get("message") or parsed.get("error_description")
    error = parsed.get("error")
    if isinstance(error, dict):
        code = code or error.get("code") or error.get("errorCode")
        message = message or error.get("message") or error.get("description")
    elif isinstance(error, str):
        message = message or error
    return (str(code)[:160] if code is not None else None,
            str(message)[:500] if message is not None else None)


def _redact_config(text):
    text = str(text or "")
    for name in ("MAYA_PUBLIC_KEY", "MAYA_SECRET_KEY", "MAYA_WEBHOOK_SECRET"):
        secret = _clean(os.getenv(name))
        if secret:
            text = text.replace(secret, "[redacted]")
    return text


def _call(path, method, payload=None):
    base = _base_url()
    key = _key_for(method)
    token = base64.b64encode((key + ":").encode()).decode("ascii")
    data = json.dumps(payload).encode() if payload is not None else None
    req = Request(base + path, data=data, method=method, headers={"Authorization": "Basic " + token, "Content-Type": "application/json"})
    try:
        with urlopen(req, timeout=20) as response:
            return json.loads(response.read().decode())
    except HTTPError as exc:
        code, provider_message = _provider_error(exc.read())
        code = _redact_config(code)
        provider_message = _redact_config(provider_message)
        host = urlsplit(base).hostname or ""
        expected_host = "pg-sandbox.paymaya.com"
        if host != expected_host:
            diagnosis = "Check MAYA_BASE_URL: this is not the expected Maya Sandbox host."
        elif exc.code == 403 and method == "GET" and path.startswith("/checkout/v1/checkouts/"):
            details = f"{code or ''} {provider_message or ''}".lower()
            if any(marker in details for marker in ("invalid key", "invalid credential", "expired key", "unauthorized", "authentication failed")):
                diagnosis = "Maya reports that the Sandbox secret key is invalid, inactive, or expired. Check the configured sk- key in the Maya Sandbox account."
            elif any(marker in details for marker in ("permission", "scope", "not allowed", "forbidden", "access denied", "not enabled")):
                diagnosis = "Maya reports a Sandbox permission restriction for GET checkout status. Check the key's checkout retrieval permission in the Maya Sandbox account."
            else:
                diagnosis = "Maya returned HTTP 403 for checkout status. The Sandbox host and sk- key format are correct, but Maya's response does not identify whether the key is inactive or GET checkout status is restricted; review the provider error below."
        elif exc.code in {401, 403}:
            diagnosis = "Maya rejected this credential for the requested operation; check that the key is active and has the required Sandbox permission."
        elif exc.code == 404:
            diagnosis = "Maya could not find this checkout. Confirm the checkout ID and Sandbox account."
        else:
            diagnosis = f"Maya Sandbox returned HTTP {exc.code}."
        logger.warning("Maya API error status=%s path=%s provider_code=%s provider_message=%s", exc.code, path, code or "(none)", provider_message or "(none)")
        detail = f" Maya error {code}: {provider_message}" if code or provider_message else ""
        raise MayaError(diagnosis + detail, status=exc.code, code=code) from exc
    except URLError as exc:
        logger.warning("Maya API connection failed path=%s reason=%s", path, _redact_config(str(getattr(exc, "reason", "unavailable"))[:200]))
        raise MayaError("Cannot reach Maya Sandbox. Check the internet connection and try again.") from exc
    except (TimeoutError, ValueError) as exc:
        raise MayaError("Maya could not complete the request. Check the Sandbox settings and try again.") from exc


def create_checkout(reference_no, amount, return_url):
    payload = {
        "totalAmount": {"value": f"{float(amount):.2f}", "currency": "PHP"},
        "requestReferenceNumber": reference_no,
        "redirectUrl": {"success": return_url, "failure": return_url, "cancel": return_url},
    }
    return _call("/checkout/v1/checkouts", "POST", payload)


def get_checkout_status(checkout_id):
    return _call("/checkout/v1/checkouts/" + quote(_clean(checkout_id), safe=""), "GET")
