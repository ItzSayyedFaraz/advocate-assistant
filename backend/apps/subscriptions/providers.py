"""Payment provider adapter (subscriptions only; client fees never pass through the platform).

* ``razorpay`` - Razorpay Subscriptions API. Use **test-mode keys** during development (free,
  no real money). Keys come from the environment only and are never stored or shown.
* ``simulated`` - a local stand-in for laptops without Razorpay keys. Its checkout page posts
  Razorpay-shaped events, **signed with the webhook secret**, through the same verification
  and processing code as real webhooks. Refused unless PAYMENTS_SIMULATED_ALLOWED is on
  (demo, test and e2e settings only).

Either way a plan becomes active **only** when a verified webhook says so (billing.handle_webhook).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import urllib.error
import urllib.request
from dataclasses import dataclass

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

RAZORPAY_API = "https://api.razorpay.com/v1"


class ProviderError(Exception):
    """The provider refused or could not be reached. The message is safe to show."""


@dataclass
class Created:
    id: str
    checkout_url: str


def name() -> str:
    return settings.PAYMENTS_PROVIDER


def webhook_secret() -> bytes:
    if settings.RAZORPAY_WEBHOOK_SECRET:
        return settings.RAZORPAY_WEBHOOK_SECRET.encode()
    if name() == "simulated" and settings.PAYMENTS_SIMULATED_ALLOWED:
        # derived, never shown; only this server can sign simulated events
        return (
            hmac.new(settings.SECRET_KEY.encode(), b"simulated-webhook", hashlib.sha256).hexdigest().encode()
        )
    return b""


def sign(body: bytes) -> str:
    """HMAC-SHA256 of the raw body, hex - Razorpay's X-Razorpay-Signature."""
    return hmac.new(webhook_secret(), body, hashlib.sha256).hexdigest()


def signature_ok(body: bytes, signature: str) -> bool:
    secret = webhook_secret()
    if not secret or not signature:
        return False
    return hmac.compare_digest(hmac.new(secret, body, hashlib.sha256).hexdigest(), signature.strip())


class Razorpay:
    def __init__(self):
        if not (settings.RAZORPAY_KEY_ID and settings.RAZORPAY_KEY_SECRET):
            raise ProviderError("Online payment is not set up on this server yet.")
        self.key_id = settings.RAZORPAY_KEY_ID
        token = f"{settings.RAZORPAY_KEY_ID}:{settings.RAZORPAY_KEY_SECRET}".encode()
        self._auth = "Basic " + base64.b64encode(token).decode()

    def _call(self, method: str, path: str, data: dict) -> dict:
        req = urllib.request.Request(  # noqa: S310 - fixed https URL
            f"{RAZORPAY_API}{path}",
            data=json.dumps(data).encode(),
            method=method,
            headers={"Authorization": self._auth, "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:  # noqa: S310
                return json.loads(resp.read(1_000_000))
        except urllib.error.HTTPError as exc:
            raise ProviderError("The payment service refused the request. Please try again later.") from exc
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            raise ProviderError("The payment service could not be reached. Please try again later.") from exc

    def create(self, *, plan_id: str, period: str, start_at: int | None, notes: dict) -> Created:
        if not plan_id:
            raise ProviderError("This plan is not set up for online payment yet.")
        body = {
            "plan_id": plan_id,
            "total_count": 10 if period == "yearly" else 120,  # renews until cancelled (10 years)
            "quantity": 1,
            "customer_notify": 1,
            "notes": notes,
        }
        if start_at:
            body["start_at"] = start_at
        data = self._call("POST", "/subscriptions", body)
        return Created(id=str(data["id"]), checkout_url=str(data.get("short_url") or ""))

    def cancel(self, provider_id: str, *, at_cycle_end: bool) -> None:
        self._call(
            "POST", f"/subscriptions/{provider_id}/cancel", {"cancel_at_cycle_end": 1 if at_cycle_end else 0}
        )


class Simulated:
    key_id = ""

    def __init__(self):
        if not settings.PAYMENTS_SIMULATED_ALLOWED:
            raise ImproperlyConfigured("The simulated payment provider is for local demos and tests only.")

    def create(self, *, plan_id: str, period: str, start_at: int | None, notes: dict) -> Created:
        sid = f"sim_sub_{secrets.token_hex(8)}"
        return Created(id=sid, checkout_url="")  # billing points it at the in-app checkout page

    def cancel(self, provider_id: str, *, at_cycle_end: bool) -> None:
        return None  # the end is applied by billing (simulated events / period-end housekeeping)


def get():
    if name() == "simulated":
        return Simulated()
    if name() == "razorpay":
        return Razorpay()
    raise ImproperlyConfigured(f"Unknown PAYMENTS_PROVIDER {name()!r}")
