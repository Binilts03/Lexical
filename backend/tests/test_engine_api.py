from collections.abc import Iterator
from datetime import date
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.auth import create_access_token
from app.api.engine import get_engine_object_storage, get_zoho_http_client
from app.application.ingestion import InMemoryObjectStorage
from app.core.config import get_settings
from app.main import app
from app.persistence.models import (
    Base,
    BillOutstandingRecord,
    ClientEntity,
    Engagement,
    NormalizedLedger,
    RawIngestion,
    SourceChannel,
    Tenant,
    User,
    ZohoAssetReferenceRecord,
)
from app.persistence.session import get_session

client = TestClient(app)


def test_msme_determination_api_returns_as_applicability() -> None:
    session, headers = _auth_session_and_headers()
    app.dependency_overrides[get_session] = _override_session(session)
    try:
        response = TestClient(app).post(
            "/engine/msme/determine",
            headers=headers,
            json={
                "securities_not_listed": True,
                "not_bank_fi_insurance": True,
                "turnover_crore": 50,
                "borrowings_crore": 10,
                "not_holding_subsidiary_of_non_msme": True,
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    assert payload["is_msme"] is True
    assert payload["as18_as28_exempt"] is True
    assert "AS18" in payload["non_applicable_standards"]


def test_msme_determination_api_requires_authentication() -> None:
    response = client.post(
        "/engine/msme/determine",
        json={
            "securities_not_listed": True,
            "not_bank_fi_insurance": True,
            "turnover_crore": 50,
            "borrowings_crore": 10,
            "not_holding_subsidiary_of_non_msme": True,
        },
    )

    assert response.status_code == 401


def test_trial_balance_validation_api_returns_canonical_signs() -> None:
    response = client.post(
        "/engine/imports/trial-balance/validate",
        json={
            "rows": [
                {"ledger_name": "Cash", "parent_group": "Cash-in-Hand", "debit": 1000},
                {"ledger_name": "Capital", "parent_group": "Capital Account", "credit": 1000},
            ]
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["rows"][0]["closing_balance"] == -1000
    assert payload["rows"][1]["closing_balance"] == 1000
    assert payload["summary"] == {
        "debit_total_cy": 1000.0,
        "credit_total_cy": 1000.0,
        "difference_cy": 0.0,
        "is_tallied": True,
        "ledger_count": 2,
        "source_channel": None,
        "primary_file_name": None,
        "primary_file_sha256": None,
    }
    assert payload["issues"] == []


def test_trial_balance_validation_api_returns_hard_block_details() -> None:
    response = client.post(
        "/engine/imports/trial-balance/validate",
        json={
            "rows": [
                {"ledger_name": "Cash", "debit": 1000},
                {"ledger_name": "Capital", "credit": 900},
            ]
        },
    )

    assert response.status_code == 422
    assert response.json()["detail"] == {
        "code": "TRIAL_BALANCE_NOT_TALLY",
        "severity": "HARD_BLOCK",
        "message": "Trial balance does not tally by 100.0.",
        "difference": 100.0,
    }


def test_trial_balance_validation_api_rejects_row_count_over_limit() -> None:
    settings = get_settings()
    previous_limit = settings.max_trial_balance_rows
    settings.max_trial_balance_rows = 1
    try:
        response = client.post(
            "/engine/imports/trial-balance/validate",
            json={
                "rows": [
                    {"ledger_name": "Cash", "debit": 1000},
                    {"ledger_name": "Capital", "credit": 1000},
                ]
            },
        )
    finally:
        settings.max_trial_balance_rows = previous_limit

    assert response.status_code == 413
    assert "row limit" in response.json()["detail"]


def test_trial_balance_validation_requires_auth_when_public_validation_disabled() -> None:
    settings = get_settings()
    previous_flag = settings.enable_public_import_validation
    settings.enable_public_import_validation = False
    try:
        response = client.post(
            "/engine/imports/trial-balance/validate",
            json={"rows": [{"ledger_name": "Cash", "debit": 1000}]},
        )
    finally:
        settings.enable_public_import_validation = previous_flag

    assert response.status_code == 401


def test_trial_balance_validation_accepts_auth_when_public_validation_disabled() -> None:
    session, headers = _auth_session_and_headers()
    settings = get_settings()
    previous_flag = settings.enable_public_import_validation
    settings.enable_public_import_validation = False
    app.dependency_overrides[get_session] = _override_session(session)
    try:
        response = TestClient(app).post(
            "/engine/imports/trial-balance/validate",
            headers=headers,
            json={
                "rows": [
                    {"ledger_name": "Cash", "debit": 1000},
                    {"ledger_name": "Capital", "credit": 1000},
                ]
            },
        )
    finally:
        app.dependency_overrides.clear()
        settings.enable_public_import_validation = previous_flag

    assert response.status_code == 200
    assert response.json()["summary"]["is_tallied"] is True


def test_note_applicability_api_preserves_fixed_numbers() -> None:
    session, headers = _auth_session_and_headers()
    app.dependency_overrides[get_session] = _override_session(session)
    try:
        response = TestClient(app).post(
            "/engine/notes/applicability",
            headers=headers,
            json={
                "is_msme": True,
                "as18_as28_exempt": True,
                "as22_deferred_tax_exemption_availed": True,
                "additional_disclosures": ["RELATED_PARTIES", "SEGMENTS"],
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    assert payload["notes"]["6"]["visible"] is False
    assert payload["notes"]["6"]["number"] == 6
    assert payload["notes"]["28"]["visible"] is False
    assert payload["notes"]["30"]["visible"] is False


def test_note_applicability_api_requires_authentication() -> None:
    response = client.post(
        "/engine/notes/applicability",
        json={
            "is_msme": True,
            "as18_as28_exempt": True,
            "as22_deferred_tax_exemption_availed": True,
            "additional_disclosures": ["RELATED_PARTIES", "SEGMENTS"],
        },
    )

    assert response.status_code == 401


def test_zoho_callback_import_persists_connected_source_package(monkeypatch) -> None:
    session = _session()
    tenant_id, user, engagement_id = _seed_connected_import_engagement(session)
    access_token = create_access_token(user)
    storage = InMemoryObjectStorage()
    http_client = httpx.Client(transport=httpx.MockTransport(_zoho_http_handler))
    monkeypatch.setenv("ZOHO_CLIENT_ID", "client-id")
    monkeypatch.setenv("ZOHO_CLIENT_SECRET", "client-secret")
    monkeypatch.setenv("ZOHO_REDIRECT_URI", "https://app.test/zoho/callback")
    monkeypatch.setenv("ZOHO_ACCOUNTS_BASE_URL", "https://accounts.zoho.in")
    get_settings.cache_clear()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_engine_object_storage] = lambda: storage
    app.dependency_overrides[get_zoho_http_client] = lambda: http_client
    try:
        test_client = TestClient(app)
        authorize_response = test_client.get(
            "/engine/zoho/oauth/authorize-url",
            headers={"Authorization": f"Bearer {access_token}"},
            params={"tenant_id": str(tenant_id)},
        )
        response = test_client.post(
            "/engine/zoho/oauth/callback-import",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "tenant_id": str(tenant_id),
                "engagement_id": str(engagement_id),
                "organization_id": "org-1",
                "code": "oauth-code",
                "state": authorize_response.json()["state"],
                "period_start": "2025-04-01",
                "period_end": "2026-03-31",
                "accounts_base_url": "https://accounts.zoho.in",
            },
        )
    finally:
        app.dependency_overrides.clear()
        http_client.close()
        get_settings.cache_clear()

    assert authorize_response.status_code == 200
    assert "client_id=client-id" in authorize_response.json()["authorize_url"]
    assert response.status_code == 201
    payload = response.json()
    assert payload["source_channel"] == "ZOHO_API"
    assert payload["status"] == "VALIDATED"
    assert payload["ledger_count"] == 2
    assert payload["receivable_count"] == 1
    assert payload["payable_count"] == 1
    assert payload["asset_reference_count"] == 1
    assert payload["object_key"] in storage.objects

    ingestion = session.scalar(select(RawIngestion))
    assert ingestion is not None
    assert ingestion.source_channel == SourceChannel.ZOHO_API
    ledgers = list(session.scalars(select(NormalizedLedger).order_by(NormalizedLedger.ledger_name)))
    assert [(ledger.ledger_name, ledger.closing_balance) for ledger in ledgers] == [
        ("Capital Account", 5000),
        ("Cash", -5000),
    ]
    assert (
        session.scalar(
            select(BillOutstandingRecord).where(BillOutstandingRecord.direction == "RECEIVABLE")
        ).party_name
        == "Alpha Customer"
    )
    assert (
        session.scalar(
            select(BillOutstandingRecord).where(BillOutstandingRecord.direction == "PAYABLE")
        ).is_msme
        is True
    )
    assert session.scalar(select(ZohoAssetReferenceRecord)).asset_name == "Laptop"


def _zoho_http_handler(request: httpx.Request) -> httpx.Response:
    if request.method == "POST" and request.url.path == "/oauth/v2/token":
        return httpx.Response(
            200,
            json={
                "access_token": "access-token",
                "refresh_token": "refresh-token",
                "accounts_server": "https://accounts.zoho.in",
                "api_domain": "https://www.zohoapis.in/books/v3",
            },
        )
    if request.url.path.endswith("/chartofaccounts"):
        return _zoho_page(
            "chartofaccounts",
            [
                {
                    "account_id": "capital",
                    "account_name": "Capital Account",
                    "account_type": "equity",
                    "current_balance": 5000,
                    "is_active": True,
                },
                {
                    "account_id": "cash",
                    "account_name": "Cash",
                    "account_type": "cash",
                    "current_balance": 5000,
                    "is_active": True,
                },
            ],
        )
    if request.url.path.endswith("/settings/openingbalances"):
        return httpx.Response(200, json={})
    if request.url.path.endswith("/contacts"):
        return _zoho_page(
            "contacts",
            [
                {
                    "contact_id": "vendor-1",
                    "custom_fields": [{"label": "MSME Registration", "value": "Yes"}],
                }
            ],
        )
    if request.url.path.endswith("/invoices"):
        if request.url.params.get("status") != "unpaid":
            return _zoho_page("invoices", [])
        return _zoho_page(
            "invoices",
            [
                {
                    "customer_name": "Alpha Customer",
                    "invoice_number": "INV-1",
                    "date": "2025-09-01",
                    "due_date": "2025-10-01",
                    "balance": 1500,
                }
            ],
        )
    if request.url.path.endswith("/bills"):
        if request.url.params.get("status") != "unpaid":
            return _zoho_page("bills", [])
        return _zoho_page(
            "bills",
            [
                {
                    "vendor_name": "Beta Supplier",
                    "vendor_id": "vendor-1",
                    "bill_number": "BILL-1",
                    "date": "2025-01-01",
                    "due_date": "2025-01-31",
                    "balance": 2000,
                }
            ],
        )
    if request.url.path.endswith("/fixedassets"):
        return _zoho_page(
            "fixedassets",
            [
                {
                    "asset_name": "Laptop",
                    "asset_number": "FA-1",
                    "purchase_price": 100000,
                    "current_value": 60000,
                }
            ],
        )
    return httpx.Response(404, json={})


def _zoho_page(collection_key: str, rows: list[dict[str, object]]) -> httpx.Response:
    return httpx.Response(
        200,
        json={collection_key: rows, "page_context": {"has_more_page": False}},
    )


def _seed_connected_import_engagement(session: Session) -> tuple[str, User, str]:
    tenant_id = uuid4()
    user_id = uuid4()
    entity_id = uuid4()
    engagement_id = uuid4()
    session.add(Tenant(tenant_id=tenant_id, firm_name="NCE Zoho Firm"))
    user = User(
        user_id=user_id,
        tenant_id=tenant_id,
        email="zoho@example.test",
        name="Zoho CA",
        role="firm_admin",
    )
    session.add(user)
    session.add(
        ClientEntity(
            entity_id=entity_id,
            tenant_id=tenant_id,
            name="M/s Zoho Traders",
            constitution="PROPRIETORSHIP",
            nature_of_business="Trading",
        )
    )
    session.add(
        Engagement(
            engagement_id=engagement_id,
            tenant_id=tenant_id,
            entity_id=entity_id,
            period_start=date(2025, 4, 1),
            period_end=date(2026, 3, 31),
            created_by=user_id,
        )
    )
    session.commit()
    return tenant_id, user, engagement_id


def _session() -> Session:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def _override_session(session: Session):
    def override_session() -> Iterator[Session]:
        yield session

    return override_session


def _auth_session_and_headers() -> tuple[Session, dict[str, str]]:
    session = _session()
    tenant_id = uuid4()
    session.add(Tenant(tenant_id=tenant_id, firm_name="Engine Test Firm"))
    user = User(
        user_id=uuid4(),
        tenant_id=tenant_id,
        email="engine@example.test",
        name="Engine CA",
        role="firm_admin",
    )
    session.add(user)
    session.commit()
    return session, {"Authorization": f"Bearer {create_access_token(user)}"}
