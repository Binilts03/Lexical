import hashlib
import hmac
import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.auth import create_access_token
from app.api.billing import get_razorpay_gateway
from app.core.config import get_settings
from app.main import app
from app.persistence.models import (
    Base,
    BillingOrder,
    BillingOrderStatus,
    BillingPlan,
    RazorpayWebhookEvent,
    Tenant,
    User,
    UserRole,
)
from app.persistence.session import get_session


class FakeRazorpayGateway:
    def __init__(self) -> None:
        self.created_payload: dict[str, object] | None = None

    def create_order(self, payload: dict[str, object]) -> dict[str, object]:
        self.created_payload = payload
        return {
            "id": "order_test_123",
            "amount": payload["amount"],
            "currency": payload["currency"],
            "status": "created",
        }

    def fetch_order(self, order_id: str) -> dict[str, object]:
        return {"id": order_id, "amount": 50_000, "currency": "INR", "status": "paid"}


def test_firm_admin_can_create_and_verify_a_razorpay_order() -> None:
    session, client, gateway, admin = _billing_client()
    try:
        order_response = client.post(
            "/billing/orders",
            headers={"X-User-Id": str(admin.user_id)},
            json={"plan": "MONTHLY"},
        )
        signature = hmac.new(
            b"key_secret_test",
            b"order_test_123|pay_test_123",
            hashlib.sha256,
        ).hexdigest()
        verify_response = client.post(
            "/billing/verify",
            headers={"X-User-Id": str(admin.user_id)},
            json={
                "razorpay_order_id": "order_test_123",
                "razorpay_payment_id": "pay_test_123",
                "razorpay_signature": signature,
            },
        )

        assert order_response.status_code == 201
        assert order_response.json() == {
            "amount": 50_000,
            "currency": "INR",
            "description": "Lexical Monthly subscription",
            "key_id": "rzp_test_public",
            "name": "Lexical",
            "razorpay_order_id": "order_test_123",
        }
        assert gateway.created_payload is not None
        assert gateway.created_payload["amount"] == 50_000
        assert "tenant" not in json.dumps(gateway.created_payload).lower()
        assert verify_response.status_code == 200
        assert verify_response.json()["status"] == "PAID"
        assert verify_response.json()["subscription_status"] == "ACTIVE"
        assert verify_response.json()["subscription_ends_at"] is not None
        assert session.scalar(select(BillingOrder)).status == BillingOrderStatus.PAID
    finally:
        _reset_app()


def test_replaying_a_paid_checkout_verification_does_not_extend_subscription() -> None:
    session, client, _gateway, admin = _billing_client()
    try:
        client.post(
            "/billing/orders",
            headers={"X-User-Id": str(admin.user_id)},
            json={"plan": "MONTHLY"},
        )
        signature = hmac.new(
            b"key_secret_test",
            b"order_test_123|pay_test_123",
            hashlib.sha256,
        ).hexdigest()
        payload = {
            "razorpay_order_id": "order_test_123",
            "razorpay_payment_id": "pay_test_123",
            "razorpay_signature": signature,
        }

        first = client.post(
            "/billing/verify",
            headers={"X-User-Id": str(admin.user_id)},
            json=payload,
        )
        first_end = first.json()["subscription_ends_at"]
        replay = client.post(
            "/billing/verify",
            headers={"X-User-Id": str(admin.user_id)},
            json=payload,
        )

        assert first.status_code == 200
        assert replay.status_code == 200
        assert replay.json()["status"] == "PAID"
        assert replay.json()["subscription_ends_at"] == first_end
        session.expire_all()
        assert session.scalar(select(BillingOrder)).status == BillingOrderStatus.PAID
    finally:
        _reset_app()


def test_cannot_create_order_while_subscription_is_active() -> None:
    session, client, _gateway, admin = _billing_client()
    tenant = session.get(Tenant, admin.tenant_id)
    assert tenant is not None
    tenant.subscription_status = "ACTIVE"
    tenant.subscription_ends_at = datetime.now(UTC) + timedelta(days=10)
    session.commit()
    try:
        response = client.post(
            "/billing/orders",
            headers={"X-User-Id": str(admin.user_id)},
            json={"plan": "MONTHLY"},
        )

        assert response.status_code == 409
    finally:
        _reset_app()


def test_verify_marks_order_failed_when_remote_order_is_not_paid() -> None:
    session, client, gateway, admin = _billing_client()
    gateway.fetch_order = lambda order_id: {  # type: ignore[method-assign]
        "id": order_id,
        "amount": 50_000,
        "currency": "INR",
        "status": "created",
    }
    try:
        client.post(
            "/billing/orders",
            headers={"X-User-Id": str(admin.user_id)},
            json={"plan": "MONTHLY"},
        )
        signature = hmac.new(
            b"key_secret_test",
            b"order_test_123|pay_test_123",
            hashlib.sha256,
        ).hexdigest()
        verify_response = client.post(
            "/billing/verify",
            headers={"X-User-Id": str(admin.user_id)},
            json={
                "razorpay_order_id": "order_test_123",
                "razorpay_payment_id": "pay_test_123",
                "razorpay_signature": signature,
            },
        )

        assert verify_response.status_code == 200
        assert verify_response.json()["status"] == "FAILED"
        session.expire_all()
        assert session.scalar(select(BillingOrder)).status == BillingOrderStatus.FAILED
    finally:
        _reset_app()


def test_billing_status_reports_an_expired_active_subscription() -> None:
    session, client, _gateway, admin = _billing_client()
    tenant = session.get(Tenant, admin.tenant_id)
    assert tenant is not None
    tenant.subscription_status = "ACTIVE"
    tenant.subscription_ends_at = datetime.now(UTC) - timedelta(seconds=1)
    session.commit()
    try:
        response = client.get(
            "/billing/status",
            headers={"X-User-Id": str(admin.user_id)},
        )

        assert response.status_code == 200
        assert response.json()["subscription_status"] == "EXPIRED"
    finally:
        _reset_app()


def test_billing_status_reports_an_expired_trial() -> None:
    session, client, _gateway, admin = _billing_client()
    tenant = session.get(Tenant, admin.tenant_id)
    assert tenant is not None
    tenant.subscription_status = "TRIAL"
    tenant.subscription_ends_at = datetime.now(UTC) - timedelta(seconds=1)
    session.commit()
    try:
        response = client.get(
            "/billing/status",
            headers={"X-User-Id": str(admin.user_id)},
        )

        assert response.status_code == 200
        assert response.json()["subscription_status"] == "EXPIRED"
    finally:
        _reset_app()


def test_razorpay_webhook_is_verified_and_idempotent() -> None:
    session, client, _gateway, admin = _billing_client()
    order = BillingOrder(
        tenant_id=admin.tenant_id,
        created_by=admin.user_id,
        plan=BillingPlan.ANNUAL,
        amount=500_000,
        currency="INR",
        receipt="lex_webhook_test",
        razorpay_order_id="order_webhook_123",
        status=BillingOrderStatus.CREATED,
    )
    session.add(order)
    session.commit()
    body = json.dumps(
        {
            "event": "payment.captured",
            "payload": {
                "payment": {
                    "entity": {
                        "id": "pay_webhook_123",
                        "order_id": "order_webhook_123",
                    }
                }
            },
        },
        separators=(",", ":"),
    ).encode()
    signature = hmac.new(b"webhook_secret_test", body, hashlib.sha256).hexdigest()
    headers = {
        "Content-Type": "application/json",
        "X-Razorpay-Event-Id": "event_test_123",
        "X-Razorpay-Signature": signature,
    }
    try:
        first = client.post("/billing/webhooks/razorpay", content=body, headers=headers)
        session.expire_all()
        first_end = session.get(Tenant, admin.tenant_id).subscription_ends_at
        duplicate = client.post("/billing/webhooks/razorpay", content=body, headers=headers)
        session.expire_all()

        assert first.status_code == 204
        assert duplicate.status_code == 204
        assert session.get(Tenant, admin.tenant_id).subscription_ends_at == first_end
        assert session.scalar(select(func.count()).select_from(RazorpayWebhookEvent)) == 1
        assert session.scalar(select(BillingOrder)).razorpay_payment_id == "pay_webhook_123"
    finally:
        _reset_app()


def test_invalid_razorpay_webhook_signature_is_rejected() -> None:
    _session, client, _gateway, _admin = _billing_client()
    try:
        response = client.post(
            "/billing/webhooks/razorpay",
            content=b'{"event":"order.paid"}',
            headers={"X-Razorpay-Signature": "0" * 64},
        )
        assert response.status_code == 400
    finally:
        _reset_app()


def test_razorpay_webhook_insert_race_is_treated_as_duplicate(monkeypatch) -> None:
    session, client, _gateway, _admin = _billing_client()
    session.add(RazorpayWebhookEvent(event_id="event_race_123", event_type="order.paid"))
    session.commit()
    original_get = session.get

    def get_past_check(entity: object, ident: object, **kwargs: object) -> object:
        if entity is RazorpayWebhookEvent:
            return None
        return original_get(entity, ident, **kwargs)

    monkeypatch.setattr(session, "get", get_past_check)
    body = b'{"event":"order.paid","payload":{}}'
    signature = hmac.new(b"webhook_secret_test", body, hashlib.sha256).hexdigest()
    try:
        response = client.post(
            "/billing/webhooks/razorpay",
            content=body,
            headers={
                "Content-Type": "application/json",
                "X-Razorpay-Event-Id": "event_race_123",
                "X-Razorpay-Signature": signature,
            },
        )

        assert response.status_code == 204
        session.expire_all()
        assert session.scalar(select(func.count()).select_from(RazorpayWebhookEvent)) == 1
    finally:
        _reset_app()


def _billing_client() -> tuple[Session, TestClient, FakeRazorpayGateway, User]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    tenant = Tenant(tenant_id=uuid4(), firm_name="Billing Test Firm")
    admin = User(
        user_id=uuid4(),
        tenant_id=tenant.tenant_id,
        email="admin@example.test",
        name="Admin",
        role=UserRole.FIRM_ADMIN,
    )
    session.add_all([tenant, admin])
    session.commit()

    def override_session() -> Iterator[Session]:
        yield session

    settings = get_settings()
    settings.app_env = "test"
    settings.allow_local_header_auth = True
    settings.razorpay_key_id = "rzp_test_public"
    settings.razorpay_key_secret = "key_secret_test"
    settings.razorpay_webhook_secret = "webhook_secret_test"
    settings.razorpay_monthly_amount_paise = 50_000
    settings.razorpay_annual_amount_paise = 500_000
    gateway = FakeRazorpayGateway()
    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_razorpay_gateway] = lambda: gateway
    return session, TestClient(app), gateway, admin


def _reset_app() -> None:
    app.dependency_overrides.clear()
    get_settings.cache_clear()


def test_firm_admin_can_create_an_order_with_jwt_bearer_token() -> None:
    _session, client, gateway, admin = _billing_client()
    try:
        order_response = client.post(
            "/billing/orders",
            headers={"Authorization": f"Bearer {create_access_token(admin)}"},
            json={"plan": "MONTHLY"},
        )

        assert order_response.status_code == 201
        assert order_response.json()["razorpay_order_id"] == "order_test_123"
        assert gateway.created_payload is not None
    finally:
        _reset_app()
