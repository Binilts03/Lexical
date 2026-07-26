from __future__ import annotations

import hashlib
import hmac
from datetime import UTC, datetime, timedelta
from typing import Protocol

import httpx

from app.core.config import Settings
from app.persistence.models import BillingOrder, BillingOrderStatus, BillingPlan, Tenant


class RazorpayGateway(Protocol):
    def create_order(self, payload: dict[str, object]) -> dict[str, object]: ...

    def fetch_order(self, order_id: str) -> dict[str, object]: ...


class HttpRazorpayGateway:
    def __init__(self, settings: Settings) -> None:
        self._auth = (settings.razorpay_key_id or "", settings.razorpay_key_secret or "")

    def create_order(self, payload: dict[str, object]) -> dict[str, object]:
        return self._request("POST", "/v1/orders", json=payload)

    def fetch_order(self, order_id: str) -> dict[str, object]:
        return self._request("GET", f"/v1/orders/{order_id}")

    def _request(self, method: str, path: str, **kwargs: object) -> dict[str, object]:
        try:
            response = httpx.request(
                method,
                f"https://api.razorpay.com{path}",
                auth=self._auth,
                timeout=10,
                **kwargs,
            )
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise RuntimeError("Razorpay request failed.") from exc
        if not isinstance(payload, dict):
            raise RuntimeError("Razorpay returned an invalid response.")
        return payload


def verify_checkout_signature(
    *,
    order_id: str,
    payment_id: str,
    signature: str,
    key_secret: str,
) -> bool:
    expected = hmac.new(
        key_secret.encode(),
        f"{order_id}|{payment_id}".encode(),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, signature)


def verify_webhook_signature(*, body: bytes, signature: str, webhook_secret: str) -> bool:
    expected = hmac.new(webhook_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def activate_subscription(tenant: Tenant, order: BillingOrder) -> None:
    if order.status == BillingOrderStatus.PAID:
        return
    now = datetime.now(UTC)
    current_end = tenant.subscription_ends_at
    if current_end is not None and current_end.tzinfo is None:
        current_end = current_end.replace(tzinfo=UTC)
    starts_at = max(now, current_end or now)
    tenant.subscription_status = "ACTIVE"
    tenant.subscription_ends_at = starts_at + timedelta(
        days=365 if order.plan == BillingPlan.ANNUAL else 30
    )
    order.status = BillingOrderStatus.PAID
    order.paid_at = now


def effective_subscription_status(tenant: Tenant) -> str:
    """Subscription status with expiry applied.

    ACTIVE and TRIAL lapse to EXPIRED once ``subscription_ends_at`` passes.
    TRIAL rows without an end date (created before trial windows existed)
    keep their TRIAL status as a grace path.
    """
    ends_at = tenant.subscription_ends_at
    if ends_at is not None and ends_at.tzinfo is None:
        ends_at = ends_at.replace(tzinfo=UTC)
    if (
        tenant.subscription_status in {"ACTIVE", "TRIAL"}
        and ends_at is not None
        and ends_at <= datetime.now(UTC)
    ):
        return "EXPIRED"
    return tenant.subscription_status
