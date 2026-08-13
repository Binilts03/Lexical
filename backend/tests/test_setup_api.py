from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.auth import create_access_token
from app.core.config import get_settings
from app.main import app
from app.persistence.models import (
    Base,
    ClientEntity,
    Engagement,
    EngagementStatus,
    EngagementWorkflowEvent,
    Tenant,
    User,
)
from app.persistence.session import get_session


def test_new_tenant_gets_a_thirty_day_trial_window() -> None:
    session = _session()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        before = datetime.now(UTC)
        tenant_response = client.post("/engine/tenants", json={"firm_name": "Trial Firm"})
        after = datetime.now(UTC)
    finally:
        app.dependency_overrides.clear()

    assert tenant_response.status_code == 201
    tenant = session.get(Tenant, UUID(tenant_response.json()["tenant_id"]))
    assert tenant is not None
    assert tenant.subscription_status == "TRIAL"
    assert tenant.subscription_ends_at is not None
    ends_at = tenant.subscription_ends_at
    if ends_at.tzinfo is None:
        ends_at = ends_at.replace(tzinfo=UTC)
    assert before + timedelta(days=30) <= ends_at <= after + timedelta(days=30)


def test_setup_api_creates_tenant_user_entity_and_engagement() -> None:
    session = _session()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        tenant_response = client.post("/engine/tenants", json={"firm_name": "NCE Test Firm"})
        user_response = client.post(
            "/engine/users",
            json={
                "tenant_id": tenant_response.json()["tenant_id"],
                "email": "ca@example.test",
                "name": "CA Reviewer",
                "role": "firm_admin",
            },
        )
        entity_response = client.post(
            "/engine/entities",
            headers={"X-User-Id": user_response.json()["user_id"]},
            json={
                "tenant_id": tenant_response.json()["tenant_id"],
                "name": "M/s Ram Traders",
                "constitution": "PROPRIETORSHIP",
                "nature_of_business": "Retail trading",
            },
        )
        engagement_response = client.post(
            "/engine/engagements",
            headers={"X-User-Id": user_response.json()["user_id"]},
            json={
                "tenant_id": tenant_response.json()["tenant_id"],
                "entity_id": entity_response.json()["entity_id"],
                "period_start": "2025-04-01",
                "period_end": "2026-03-31",
                "created_by": user_response.json()["user_id"],
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert tenant_response.status_code == 201
    assert user_response.status_code == 201
    assert entity_response.status_code == 201
    assert engagement_response.status_code == 201
    assert session.scalar(select(Tenant).where(Tenant.firm_name == "NCE Test Firm")) is not None
    assert session.scalar(select(User).where(User.email == "ca@example.test")) is not None
    assert (
        session.scalar(select(ClientEntity).where(ClientEntity.name == "M/s Ram Traders"))
        is not None
    )
    assert session.scalar(select(Engagement)) is not None
    assert engagement_response.json()["status"] == "DRAFT"


def test_engagement_api_rejects_removed_statement_basis_field() -> None:
    session = _session()
    tenant = Tenant(firm_name="NCE Test Firm")
    session.add(tenant)
    session.flush()
    admin = User(
        tenant_id=tenant.tenant_id,
        email="admin@example.test",
        name="CA Admin",
        role="firm_admin",
    )
    entity = ClientEntity(
        tenant_id=tenant.tenant_id,
        name="Example LLP",
        constitution="LLP",
    )
    session.add_all([admin, entity])
    session.commit()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        create_response = client.post(
            "/engine/engagements",
            headers={"X-User-Id": str(admin.user_id)},
            json={
                "created_by": str(admin.user_id),
                "entity_id": str(entity.entity_id),
                "period_start": "2025-04-01",
                "period_end": "2026-03-31",
                "statement_basis": "PROJECTED",
            },
        )
        engagement = Engagement(
            tenant_id=tenant.tenant_id,
            entity_id=entity.entity_id,
            period_start=datetime(2025, 4, 1).date(),
            period_end=datetime(2026, 3, 31).date(),
            created_by=admin.user_id,
        )
        session.add(engagement)
        session.commit()
        update_response = client.patch(
            f"/engine/engagements/{engagement.engagement_id}",
            headers={"X-User-Id": str(admin.user_id)},
            json={"statement_basis": "PROJECTED"},
        )
    finally:
        app.dependency_overrides.clear()

    assert create_response.status_code == 422
    assert update_response.status_code == 422


def test_firm_admin_can_be_default_processor_without_separate_processor_user() -> None:
    session = _session()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        tenant = client.post("/engine/tenants", json={"firm_name": "NCE Test Firm"}).json()
        admin = client.post(
            "/engine/users",
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "admin@example.test",
                "name": "CA Admin",
                "role": "firm_admin",
            },
        ).json()
        headers = {"X-User-Id": admin["user_id"]}
        entity = client.post(
            "/engine/entities",
            headers=headers,
            json={
                "tenant_id": tenant["tenant_id"],
                "name": "Admin Processor Client",
                "constitution": "PROPRIETORSHIP",
            },
        ).json()
        engagement = client.post(
            "/engine/engagements",
            headers=headers,
            json={
                "tenant_id": tenant["tenant_id"],
                "entity_id": entity["entity_id"],
                "period_start": "2025-04-01",
                "period_end": "2026-03-31",
                "created_by": admin["user_id"],
            },
        ).json()
        assign_response = client.post(
            f"/engine/engagements/{engagement['engagement_id']}/assign",
            headers=headers,
            json={
                "tenant_id": tenant["tenant_id"],
                "processor_id": admin["user_id"],
                "comment": "Firm admin is default processor.",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert assign_response.status_code == 200
    assert assign_response.json()["assigned_processor_id"] == admin["user_id"]
    assert assign_response.json()["assigned_reviewer_id"] is None


def test_engagement_creation_rolls_back_when_initial_assignment_is_invalid() -> None:
    session = _session()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        tenant = client.post("/engine/tenants", json={"firm_name": "Atomic Firm"}).json()
        admin = client.post(
            "/engine/users",
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "atomic-admin@example.test",
                "name": "Admin",
                "role": "firm_admin",
            },
        ).json()
        processor = client.post(
            "/engine/users",
            headers={"X-User-Id": admin["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "wrong-reviewer@example.test",
                "name": "Processor",
                "role": "processor",
            },
        ).json()
        entity = client.post(
            "/engine/entities",
            headers={"X-User-Id": admin["user_id"]},
            json={"name": "Atomic Client", "constitution": "PROPRIETORSHIP"},
        ).json()
        response = client.post(
            "/engine/engagements",
            headers={"X-User-Id": admin["user_id"]},
            json={
                "entity_id": entity["entity_id"],
                "period_start": "2025-04-01",
                "period_end": "2026-03-31",
                "created_by": admin["user_id"],
                "reviewer_id": processor["user_id"],
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422
    assert session.scalar(select(Engagement)) is None


def test_setup_api_accepts_fy_2024_25_and_later_but_rejects_earlier_periods() -> None:
    session = _session()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        tenant = client.post("/engine/tenants", json={"firm_name": "NCE Test Firm"}).json()
        admin = client.post(
            "/engine/users",
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "admin@example.test",
                "name": "Admin",
                "role": "firm_admin",
            },
        ).json()
        headers = {"X-User-Id": admin["user_id"]}
        fy_2024_entity = client.post(
            "/engine/entities",
            headers=headers,
            json={
                "tenant_id": tenant["tenant_id"],
                "name": "FY 2024 Client",
                "constitution": "PROPRIETORSHIP",
            },
        ).json()
        fy_2025_entity = client.post(
            "/engine/entities",
            headers=headers,
            json={
                "tenant_id": tenant["tenant_id"],
                "name": "FY 2025 Client",
                "constitution": "PROPRIETORSHIP",
            },
        ).json()
        old_entity = client.post(
            "/engine/entities",
            headers=headers,
            json={
                "tenant_id": tenant["tenant_id"],
                "name": "Old Client",
                "constitution": "PROPRIETORSHIP",
            },
        ).json()
        fy_2024 = client.post(
            "/engine/engagements",
            headers=headers,
            json={
                "tenant_id": tenant["tenant_id"],
                "entity_id": fy_2024_entity["entity_id"],
                "period_start": "2024-04-01",
                "period_end": "2025-03-31",
                "created_by": admin["user_id"],
            },
        )
        fy_2025 = client.post(
            "/engine/engagements",
            headers=headers,
            json={
                "tenant_id": tenant["tenant_id"],
                "entity_id": fy_2025_entity["entity_id"],
                "period_start": "2025-04-01",
                "period_end": "2026-03-31",
                "created_by": admin["user_id"],
            },
        )
        old_period = client.post(
            "/engine/engagements",
            headers=headers,
            json={
                "tenant_id": tenant["tenant_id"],
                "entity_id": old_entity["entity_id"],
                "period_start": "2023-04-01",
                "period_end": "2024-03-31",
                "created_by": admin["user_id"],
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert fy_2024.status_code == 201
    assert fy_2025.status_code == 201
    assert old_period.status_code == 422
    assert old_period.json() == {
        "detail": "Financial statement preparation is supported from FY 2024-25 onward."
    }


def test_setup_list_apis_are_tenant_scoped_and_include_assignment_names() -> None:
    session = _session()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        tenant = client.post("/engine/tenants", json={"firm_name": "Firm A"}).json()
        other_tenant = client.post("/engine/tenants", json={"firm_name": "Firm B"}).json()
        admin = client.post(
            "/engine/users",
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "admin@example.test",
                "name": "Admin",
                "role": "firm_admin",
            },
        ).json()
        headers = {"X-User-Id": admin["user_id"]}
        processor = client.post(
            "/engine/users",
            headers=headers,
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "processor@example.test",
                "name": "Neha Shah",
                "role": "processor",
            },
        ).json()
        reviewer = client.post(
            "/engine/users",
            headers=headers,
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "reviewer@example.test",
                "name": "Rohit Mehta",
                "role": "reviewer",
            },
        ).json()
        other_admin = client.post(
            "/engine/users",
            json={
                "tenant_id": other_tenant["tenant_id"],
                "email": "other@example.test",
                "name": "Other Admin",
                "role": "firm_admin",
            },
        ).json()
        client.post(
            "/engine/entities",
            headers={"X-User-Id": other_admin["user_id"]},
            json={
                "tenant_id": other_tenant["tenant_id"],
                "name": "Other Client",
                "constitution": "PROPRIETORSHIP",
            },
        )
        entity = client.post(
            "/engine/entities",
            headers=headers,
            json={
                "tenant_id": tenant["tenant_id"],
                "name": "ABC Manufacturing Pvt. Ltd.",
                "constitution": "OTHER",
            },
        ).json()
        engagement = client.post(
            "/engine/engagements",
            headers=headers,
            json={
                "tenant_id": tenant["tenant_id"],
                "entity_id": entity["entity_id"],
                "period_start": "2025-04-01",
                "period_end": "2026-03-31",
                "created_by": admin["user_id"],
            },
        ).json()
        client.post(
            f"/engine/engagements/{engagement['engagement_id']}/assign",
            headers=headers,
            json={
                "tenant_id": tenant["tenant_id"],
                "processor_id": processor["user_id"],
                "reviewer_id": reviewer["user_id"],
            },
        )
        processors = client.get(
            f"/engine/tenants/{tenant['tenant_id']}/users",
            headers=headers,
            params={"role": "processor"},
        )
        entities = client.get(
            "/engine/entities",
            headers=headers,
            params={"tenant_id": tenant["tenant_id"]},
        )
        engagements = client.get(
            "/engine/engagements",
            headers=headers,
            params={"tenant_id": tenant["tenant_id"]},
        )
    finally:
        app.dependency_overrides.clear()

    assert processors.status_code == 200
    assert [user["name"] for user in processors.json()] == ["Neha Shah"]
    assert entities.status_code == 200
    assert [entity["name"] for entity in entities.json()] == ["ABC Manufacturing Pvt. Ltd."]
    assert engagements.status_code == 200
    assert engagements.json() == [
        {
            "engagement_id": engagement["engagement_id"],
            "tenant_id": tenant["tenant_id"],
            "entity_id": entity["entity_id"],
            "period_start": "2025-04-01",
            "period_end": "2026-03-31",
            "comparative_period_start": None,
            "comparative_period_end": None,
            "status": "DRAFT",
            "created_by": admin["user_id"],
            "assigned_processor_id": processor["user_id"],
            "assigned_reviewer_id": reviewer["user_id"],
            "approved_by": None,
            "approved_at": None,
            "is_active": True,
            "entity_name": "ABC Manufacturing Pvt. Ltd.",
            "constitution": "OTHER",
            "assigned_processor_name": "Neha Shah",
            "assigned_reviewer_name": "Rohit Mehta",
        }
    ]


def test_setup_api_rejects_engagement_when_entity_or_user_is_outside_tenant() -> None:
    session = _session()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        tenant_a = client.post("/engine/tenants", json={"firm_name": "Firm A"}).json()
        tenant_b = client.post("/engine/tenants", json={"firm_name": "Firm B"}).json()
        user_a = client.post(
            "/engine/users",
            json={
                "tenant_id": tenant_a["tenant_id"],
                "email": "a@example.test",
                "name": "A",
                "role": "firm_admin",
            },
        ).json()
        user_b = client.post(
            "/engine/users",
            json={
                "tenant_id": tenant_b["tenant_id"],
                "email": "b@example.test",
                "name": "B",
                "role": "firm_admin",
            },
        ).json()
        entity_b = client.post(
            "/engine/entities",
            headers={"X-User-Id": user_b["user_id"]},
            json={
                "tenant_id": tenant_b["tenant_id"],
                "name": "Other Entity",
                "constitution": "PROPRIETORSHIP",
            },
        ).json()
        response = client.post(
            "/engine/engagements",
            headers={"X-User-Id": user_a["user_id"]},
            json={
                "tenant_id": tenant_a["tenant_id"],
                "entity_id": entity_b["entity_id"],
                "period_start": "2025-04-01",
                "period_end": "2026-03-31",
                "created_by": user_a["user_id"],
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422
    assert response.json() == {"detail": "Entity does not belong to tenant."}


def test_setup_api_requires_authenticated_user_for_entity_creation() -> None:
    session = _session()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        tenant = client.post("/engine/tenants", json={"firm_name": "NCE Test Firm"}).json()
        response = client.post(
            "/engine/entities",
            json={
                "tenant_id": tenant["tenant_id"],
                "name": "M/s Ram Traders",
                "constitution": "PROPRIETORSHIP",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 401
    assert response.json() == {"detail": "Missing X-User-Id header."}


def test_setup_api_requires_authentication_to_add_users_to_existing_tenant() -> None:
    session = _session()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        tenant = client.post("/engine/tenants", json={"firm_name": "NCE Test Firm"}).json()
        client.post(
            "/engine/users",
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "admin@example.test",
                "name": "Admin",
                "role": "firm_admin",
            },
        )
        response = client.post(
            "/engine/users",
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "processor@example.test",
                "name": "Processor",
                "role": "processor",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 401
    assert response.json() == {
        "detail": "Authentication is required to create users for an existing tenant."
    }


def test_setup_api_rejects_short_passwords() -> None:
    session = _session()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        tenant = client.post("/engine/tenants", json={"firm_name": "NCE Test Firm"}).json()
        response = client.post(
            "/engine/users",
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "admin@example.test",
                "name": "Admin",
                "role": "firm_admin",
                "password": "too-short",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422


def test_production_bootstrap_uses_atomic_signup_and_requires_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _session()

    def override_session() -> Iterator[Session]:
        yield session

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("ALLOWED_HOSTS", '["fs.example.test"]')
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", '["https://fs.example.test"]')
    monkeypatch.setenv("ENABLE_PUBLIC_SIGNUP", "true")
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+psycopg://nce:strong-password@postgres:5432/nce_fs_engine",
    )
    monkeypatch.setenv("S3_ACCESS_KEY_ID", "prod-access-key")
    monkeypatch.setenv("S3_SECRET_ACCESS_KEY", "prod-secret-key")
    monkeypatch.setenv("S3_BUCKET", "nce-fs-engine-production")
    monkeypatch.setenv("SECRET_KEY", "deployment-specific-secret")
    get_settings.cache_clear()
    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        legacy_response = client.post("/engine/tenants", json={"firm_name": "NCE Test Firm"})
        response = client.post(
            "/auth/signup",
            json={
                "firm_name": "NCE Test Firm",
                "email": "admin@example.test",
                "admin_name": "Admin",
            },
        )
    finally:
        app.dependency_overrides.clear()
        get_settings.cache_clear()

    assert legacy_response.status_code == 410
    assert response.status_code == 422


def test_setup_api_scopes_entity_creation_to_authenticated_tenant() -> None:
    session = _session()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        tenant_a = client.post("/engine/tenants", json={"firm_name": "Firm A"}).json()
        user_a = client.post(
            "/engine/users",
            json={
                "tenant_id": tenant_a["tenant_id"],
                "email": "a@example.test",
                "name": "A",
                "role": "firm_admin",
            },
        ).json()
        response = client.post(
            "/engine/entities",
            headers={"X-User-Id": user_a["user_id"]},
            json={
                "name": "Tenant A Entity",
                "constitution": "PROPRIETORSHIP",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 201
    assert response.json()["tenant_id"] == tenant_a["tenant_id"]


def test_setup_api_rejects_entity_creation_by_processor_role() -> None:
    session = _session()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        tenant = client.post("/engine/tenants", json={"firm_name": "NCE Test Firm"}).json()
        admin = client.post(
            "/engine/users",
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "admin@example.test",
                "name": "Admin",
                "role": "firm_admin",
            },
        ).json()
        processor = client.post(
            "/engine/users",
            headers={"X-User-Id": admin["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "processor@example.test",
                "name": "Processor",
                "role": "processor",
            },
        ).json()
        response = client.post(
            "/engine/entities",
            headers={"X-User-Id": processor["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "name": "M/s Ram Traders",
                "constitution": "PROPRIETORSHIP",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 403
    assert "firm_admin" in response.json()["detail"]


def test_draft_submission_requires_ready_canonical_state() -> None:
    session = _session()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        tenant = client.post("/engine/tenants", json={"firm_name": "NCE Test Firm"}).json()
        user = client.post(
            "/engine/users",
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "admin@example.test",
                "name": "Admin",
                "role": "firm_admin",
            },
        ).json()
        entity = client.post(
            "/engine/entities",
            headers={"X-User-Id": user["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "name": "M/s Ram Traders",
                "constitution": "PROPRIETORSHIP",
            },
        ).json()
        engagement = client.post(
            "/engine/engagements",
            headers={"X-User-Id": user["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "entity_id": entity["entity_id"],
                "period_start": "2025-04-01",
                "period_end": "2026-03-31",
                "created_by": user["user_id"],
            },
        ).json()
        submit_response = client.post(
            f"/engine/engagements/{engagement['engagement_id']}/submit-review",
            headers={"X-User-Id": user["user_id"]},
            params={"tenant_id": tenant["tenant_id"]},
        )
    finally:
        app.dependency_overrides.clear()

    assert submit_response.status_code == 422
    assert (
        "Draft cannot be submitted until validation blockers are resolved"
        in submit_response.json()["detail"]
    )
    assert [event.action for event in session.query(EngagementWorkflowEvent).all()] == ["ASSIGNED"]


def test_engagement_assignment_and_comments_are_durable_workflow_events() -> None:
    session = _session()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        tenant = client.post("/engine/tenants", json={"firm_name": "NCE Test Firm"}).json()
        admin = client.post(
            "/engine/users",
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "admin@example.test",
                "name": "Admin",
                "role": "firm_admin",
            },
        ).json()
        processor = client.post(
            "/engine/users",
            headers={"X-User-Id": admin["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "processor@example.test",
                "name": "Processor",
                "role": "processor",
            },
        ).json()
        reviewer = client.post(
            "/engine/users",
            headers={"X-User-Id": admin["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "reviewer@example.test",
                "name": "Reviewer",
                "role": "reviewer",
            },
        ).json()
        entity = client.post(
            "/engine/entities",
            headers={"X-User-Id": admin["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "name": "M/s Ram Traders",
                "constitution": "PROPRIETORSHIP",
            },
        ).json()
        engagement = client.post(
            "/engine/engagements",
            headers={"X-User-Id": admin["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "entity_id": entity["entity_id"],
                "period_start": "2025-04-01",
                "period_end": "2026-03-31",
                "created_by": admin["user_id"],
            },
        ).json()
        assign_response = client.post(
            f"/engine/engagements/{engagement['engagement_id']}/assign",
            headers={"X-User-Id": admin["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "processor_id": processor["user_id"],
                "reviewer_id": reviewer["user_id"],
                "comment": "Processor prepares, reviewer approves.",
            },
        )
        comment_response = client.post(
            f"/engine/engagements/{engagement['engagement_id']}/comments",
            headers={"X-User-Id": processor["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "comment": "Note 5 borrowing terms pending from client.",
            },
        )
        workflow_response = client.get(
            f"/engine/engagements/{engagement['engagement_id']}/workflow",
            headers={"X-User-Id": reviewer["user_id"]},
            params={"tenant_id": tenant["tenant_id"]},
        )
    finally:
        app.dependency_overrides.clear()

    assert assign_response.status_code == 200
    assert assign_response.json()["assigned_processor_id"] == processor["user_id"]
    assert assign_response.json()["assigned_reviewer_id"] == reviewer["user_id"]
    assert comment_response.status_code == 200
    assert comment_response.json()["action"] == "COMMENTED"
    assert workflow_response.status_code == 200
    workflow = workflow_response.json()
    assert [event["action"] for event in workflow] == ["ASSIGNED", "ASSIGNED", "COMMENTED"]
    assert workflow[1]["processor_id"] == processor["user_id"]
    assert workflow[1]["reviewer_id"] == reviewer["user_id"]
    assert workflow[2]["comment"] == "Note 5 borrowing terms pending from client."


def test_engagement_assignment_rejects_wrong_user_role() -> None:
    session = _session()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        tenant = client.post("/engine/tenants", json={"firm_name": "NCE Test Firm"}).json()
        admin = client.post(
            "/engine/users",
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "admin@example.test",
                "name": "Admin",
                "role": "firm_admin",
            },
        ).json()
        reviewer = client.post(
            "/engine/users",
            headers={"X-User-Id": admin["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "reviewer@example.test",
                "name": "Reviewer",
                "role": "reviewer",
            },
        ).json()
        entity = client.post(
            "/engine/entities",
            headers={"X-User-Id": admin["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "name": "M/s Ram Traders",
                "constitution": "PROPRIETORSHIP",
            },
        ).json()
        engagement = client.post(
            "/engine/engagements",
            headers={"X-User-Id": admin["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "entity_id": entity["entity_id"],
                "period_start": "2025-04-01",
                "period_end": "2026-03-31",
                "created_by": admin["user_id"],
            },
        ).json()
        response = client.post(
            f"/engine/engagements/{engagement['engagement_id']}/assign",
            headers={"X-User-Id": admin["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "processor_id": reviewer["user_id"],
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422
    assert response.json() == {
        "detail": "Assigned user must have an active allowed role: firm_admin, processor."
    }


def test_reviewer_cannot_assign_unassigned_engagement() -> None:
    session = _session()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        tenant = client.post("/engine/tenants", json={"firm_name": "NCE Test Firm"}).json()
        admin = client.post(
            "/engine/users",
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "admin@example.test",
                "name": "Admin",
                "role": "firm_admin",
            },
        ).json()
        reviewer = client.post(
            "/engine/users",
            headers={"X-User-Id": admin["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "reviewer@example.test",
                "name": "Reviewer",
                "role": "reviewer",
            },
        ).json()
        processor = client.post(
            "/engine/users",
            headers={"X-User-Id": admin["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "processor@example.test",
                "name": "Processor",
                "role": "processor",
            },
        ).json()
        entity = client.post(
            "/engine/entities",
            headers={"X-User-Id": admin["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "name": "M/s Ram Traders",
                "constitution": "PROPRIETORSHIP",
            },
        ).json()
        engagement = client.post(
            "/engine/engagements",
            headers={"X-User-Id": admin["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "entity_id": entity["entity_id"],
                "period_start": "2025-04-01",
                "period_end": "2026-03-31",
                "created_by": admin["user_id"],
            },
        ).json()
        response = client.post(
            f"/engine/engagements/{engagement['engagement_id']}/assign",
            headers={"X-User-Id": reviewer["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "processor_id": processor["user_id"],
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 403
    assert response.json() == {"detail": "Action requires one of these roles: firm_admin."}


def test_reviewer_cannot_mutate_hidden_client_or_engagement() -> None:
    session = _session()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        tenant = client.post("/engine/tenants", json={"firm_name": "NCE Test Firm"}).json()
        admin = client.post(
            "/engine/users",
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "admin-hidden@example.test",
                "name": "Admin",
                "role": "firm_admin",
            },
        ).json()
        reviewer = client.post(
            "/engine/users",
            headers={"X-User-Id": admin["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "reviewer-hidden@example.test",
                "name": "Reviewer",
                "role": "reviewer",
            },
        ).json()
        entity = client.post(
            "/engine/entities",
            headers={"X-User-Id": admin["user_id"]},
            json={"name": "Hidden Client", "constitution": "PROPRIETORSHIP"},
        ).json()
        engagement = client.post(
            "/engine/engagements",
            headers={"X-User-Id": admin["user_id"]},
            json={
                "entity_id": entity["entity_id"],
                "period_start": "2025-04-01",
                "period_end": "2026-03-31",
                "created_by": admin["user_id"],
            },
        ).json()
        reviewer_headers = {"X-User-Id": reviewer["user_id"]}
        visible_entities = client.get("/engine/entities", headers=reviewer_headers)
        entity_update = client.patch(
            f"/engine/entities/{entity['entity_id']}",
            headers=reviewer_headers,
            json={"name": "Leaked"},
        )
        engagement_update = client.patch(
            f"/engine/engagements/{engagement['engagement_id']}",
            headers=reviewer_headers,
            json={"is_active": False},
        )
    finally:
        app.dependency_overrides.clear()

    assert visible_entities.json() == []
    assert entity_update.status_code == 403
    assert engagement_update.status_code == 403


def test_processor_cannot_approve_engagement() -> None:
    session = _session()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        tenant = client.post("/engine/tenants", json={"firm_name": "NCE Test Firm"}).json()
        admin = client.post(
            "/engine/users",
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "admin@example.test",
                "name": "Admin",
                "role": "firm_admin",
            },
        ).json()
        processor = client.post(
            "/engine/users",
            headers={"X-User-Id": admin["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "processor@example.test",
                "name": "Processor",
                "role": "processor",
            },
        ).json()
        entity = client.post(
            "/engine/entities",
            headers={"X-User-Id": admin["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "name": "M/s Ram Traders",
                "constitution": "PROPRIETORSHIP",
            },
        ).json()
        engagement = client.post(
            "/engine/engagements",
            headers={"X-User-Id": admin["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "entity_id": entity["entity_id"],
                "period_start": "2025-04-01",
                "period_end": "2026-03-31",
                "created_by": admin["user_id"],
            },
        ).json()
        client.post(
            f"/engine/engagements/{engagement['engagement_id']}/submit-review",
            headers={"X-User-Id": processor["user_id"]},
            params={"tenant_id": tenant["tenant_id"]},
        )
        response = client.post(
            f"/engine/engagements/{engagement['engagement_id']}/approve",
            headers={"X-User-Id": processor["user_id"]},
            params={"tenant_id": tenant["tenant_id"]},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 403
    assert "reviewer" in response.json()["detail"]


def test_approved_engagement_can_be_returned_to_draft_and_clears_approval_audit() -> None:
    session = _session()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        tenant = client.post("/engine/tenants", json={"firm_name": "NCE Test Firm"}).json()
        admin = client.post(
            "/engine/users",
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "admin@example.test",
                "name": "Admin",
                "role": "firm_admin",
            },
        ).json()
        reviewer = client.post(
            "/engine/users",
            headers={"X-User-Id": admin["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "reviewer@example.test",
                "name": "Reviewer",
                "role": "reviewer",
            },
        ).json()
        entity = client.post(
            "/engine/entities",
            headers={"X-User-Id": admin["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "name": "M/s Ram Traders",
                "constitution": "PROPRIETORSHIP",
            },
        ).json()
        engagement = client.post(
            "/engine/engagements",
            headers={"X-User-Id": admin["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "entity_id": entity["entity_id"],
                "period_start": "2025-04-01",
                "period_end": "2026-03-31",
                "created_by": admin["user_id"],
                "reviewer_id": reviewer["user_id"],
            },
        ).json()
        engagement_row = session.get(Engagement, UUID(engagement["engagement_id"]))
        assert engagement_row is not None
        engagement_row.assigned_reviewer_id = UUID(reviewer["user_id"])
        engagement_row.status = EngagementStatus.APPROVED
        engagement_row.approved_by = UUID(reviewer["user_id"])
        engagement_row.approved_at = datetime.now(UTC)
        session.commit()
        response = client.post(
            f"/engine/engagements/{engagement['engagement_id']}/return-to-draft",
            headers={"X-User-Id": admin["user_id"]},
            params={"tenant_id": tenant["tenant_id"]},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json()["status"] == "DRAFT"
    assert response.json()["approved_by"] is None
    assert response.json()["approved_at"] is None


def test_exported_engagement_can_be_reopened_to_draft() -> None:
    session = _session()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        tenant = client.post("/engine/tenants", json={"firm_name": "NCE Test Firm"}).json()
        admin = client.post(
            "/engine/users",
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "admin@example.test",
                "name": "Admin",
                "role": "firm_admin",
            },
        ).json()
        reviewer = client.post(
            "/engine/users",
            headers={"X-User-Id": admin["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "reviewer@example.test",
                "name": "Reviewer",
                "role": "reviewer",
            },
        ).json()
        processor = client.post(
            "/engine/users",
            headers={"X-User-Id": admin["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "reopen-processor@example.test",
                "name": "Processor",
                "role": "processor",
            },
        ).json()
        entity = client.post(
            "/engine/entities",
            headers={"X-User-Id": admin["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "name": "M/s Ram Traders",
                "constitution": "PROPRIETORSHIP",
            },
        ).json()
        engagement = client.post(
            "/engine/engagements",
            headers={"X-User-Id": admin["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "entity_id": entity["entity_id"],
                "period_start": "2025-04-01",
                "period_end": "2026-03-31",
                "created_by": admin["user_id"],
                "processor_id": processor["user_id"],
                "reviewer_id": reviewer["user_id"],
            },
        ).json()
        engagement_row = session.get(Engagement, UUID(engagement["engagement_id"]))
        assert engagement_row is not None
        engagement_row.assigned_reviewer_id = UUID(reviewer["user_id"])
        engagement_row.assigned_processor_id = UUID(processor["user_id"])
        engagement_row.status = EngagementStatus.EXPORTED
        engagement_row.approved_by = UUID(reviewer["user_id"])
        engagement_row.approved_at = datetime.now(UTC)
        session.commit()
        processor_response = client.post(
            f"/engine/engagements/{engagement['engagement_id']}/reopen",
            headers={"X-User-Id": processor["user_id"]},
            params={"tenant_id": tenant["tenant_id"]},
        )
        response = client.post(
            f"/engine/engagements/{engagement['engagement_id']}/reopen",
            headers={"X-User-Id": reviewer["user_id"]},
            params={"tenant_id": tenant["tenant_id"]},
        )
        events = session.scalars(
            select(EngagementWorkflowEvent).where(
                EngagementWorkflowEvent.engagement_id == UUID(engagement["engagement_id"]),
                EngagementWorkflowEvent.action == "REOPENED",
            )
        ).all()
    finally:
        app.dependency_overrides.clear()

    assert processor_response.status_code == 403
    assert response.status_code == 200
    assert response.json()["status"] == "DRAFT"
    assert response.json()["approved_by"] is None
    assert response.json()["approved_at"] is None
    assert len(events) == 1


def test_reopen_rejects_engagement_that_is_not_exported() -> None:
    session = _session()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        tenant = client.post("/engine/tenants", json={"firm_name": "NCE Test Firm"}).json()
        admin = client.post(
            "/engine/users",
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "admin@example.test",
                "name": "Admin",
                "role": "firm_admin",
            },
        ).json()
        entity = client.post(
            "/engine/entities",
            headers={"X-User-Id": admin["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "name": "M/s Ram Traders",
                "constitution": "PROPRIETORSHIP",
            },
        ).json()
        engagement = client.post(
            "/engine/engagements",
            headers={"X-User-Id": admin["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "entity_id": entity["entity_id"],
                "period_start": "2025-04-01",
                "period_end": "2026-03-31",
                "created_by": admin["user_id"],
            },
        ).json()
        response = client.post(
            f"/engine/engagements/{engagement['engagement_id']}/reopen",
            headers={"X-User-Id": admin["user_id"]},
            params={"tenant_id": tenant["tenant_id"]},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 409
    assert response.json() == {"detail": "Only exported engagements can be reopened."}


def test_approve_engagement_revalidates_hard_blockers() -> None:
    session = _session()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        tenant = client.post("/engine/tenants", json={"firm_name": "NCE Test Firm"}).json()
        admin = client.post(
            "/engine/users",
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "admin@example.test",
                "name": "Admin",
                "role": "firm_admin",
            },
        ).json()
        entity = client.post(
            "/engine/entities",
            headers={"X-User-Id": admin["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "name": "M/s Ram Traders",
                "constitution": "PROPRIETORSHIP",
            },
        ).json()
        engagement = client.post(
            "/engine/engagements",
            headers={"X-User-Id": admin["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "entity_id": entity["entity_id"],
                "period_start": "2025-04-01",
                "period_end": "2026-03-31",
                "created_by": admin["user_id"],
            },
        ).json()
        # Force the engagement into IN_REVIEW without resolving blockers,
        # simulating a draft that became invalid after submission.
        engagement_row = session.get(Engagement, UUID(engagement["engagement_id"]))
        assert engagement_row is not None
        reviewer_id = uuid4()
        session.add(
            User(
                user_id=reviewer_id,
                tenant_id=UUID(tenant["tenant_id"]),
                email="reviewer-blockers@example.test",
                name="Reviewer",
                role="reviewer",
            )
        )
        engagement_row.assigned_reviewer_id = reviewer_id
        engagement_row.status = EngagementStatus.IN_REVIEW
        session.commit()
        response = client.post(
            f"/engine/engagements/{engagement['engagement_id']}/approve",
            headers={"X-User-Id": str(reviewer_id)},
            params={"tenant_id": tenant["tenant_id"]},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422
    assert "cannot be approved until validation blockers are resolved" in response.json()["detail"]
    assert "NO_CLASSIFICATIONS" in response.json()["detail"]


def test_public_signup_first_user_must_be_firm_admin() -> None:
    session = _session()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        tenant = client.post("/engine/tenants", json={"firm_name": "NCE Test Firm"}).json()
        response = client.post(
            "/engine/users",
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "processor@example.test",
                "name": "Processor",
                "role": "processor",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422
    assert response.json()["detail"] == "The first public signup user must be a firm admin."


def test_create_user_with_duplicate_email_returns_409() -> None:
    session = _session()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        tenant = client.post("/engine/tenants", json={"firm_name": "NCE Test Firm"}).json()
        admin = client.post(
            "/engine/users",
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "admin@example.test",
                "name": "Admin",
                "role": "firm_admin",
            },
        ).json()
        response = client.post(
            "/engine/users",
            headers={"X-User-Id": admin["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "Admin@example.test",
                "name": "Admin Again",
                "role": "reviewer",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 409
    assert response.json() == {"detail": "An account with this email already exists."}


def test_tenant_with_only_deactivated_users_cannot_be_taken_over() -> None:
    session = _session()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        tenant = client.post("/engine/tenants", json={"firm_name": "NCE Test Firm"}).json()
        admin = client.post(
            "/engine/users",
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "admin@example.test",
                "name": "Admin",
                "role": "firm_admin",
            },
        ).json()
        admin_row = session.get(User, UUID(admin["user_id"]))
        assert admin_row is not None
        admin_row.is_active = False
        session.commit()
        response = client.post(
            "/engine/users",
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "new-admin@example.test",
                "name": "New Admin",
                "role": "firm_admin",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 401
    assert response.json() == {
        "detail": "Authentication is required to create users for an existing tenant."
    }


def test_non_admin_engagement_list_is_limited_to_assigned_engagements() -> None:
    session = _session()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        tenant = client.post("/engine/tenants", json={"firm_name": "NCE Test Firm"}).json()
        admin = client.post(
            "/engine/users",
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "admin@example.test",
                "name": "Admin",
                "role": "firm_admin",
            },
        ).json()
        processor = client.post(
            "/engine/users",
            headers={"X-User-Id": admin["user_id"]},
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "processor@example.test",
                "name": "Processor",
                "role": "processor",
            },
        ).json()
        headers = {"X-User-Id": admin["user_id"]}
        first_entity = client.post(
            "/engine/entities",
            headers=headers,
            json={"tenant_id": tenant["tenant_id"], "name": "Assigned", "constitution": "LLP"},
        ).json()
        second_entity = client.post(
            "/engine/entities",
            headers=headers,
            json={"tenant_id": tenant["tenant_id"], "name": "Unassigned", "constitution": "LLP"},
        ).json()
        first_engagement = client.post(
            "/engine/engagements",
            headers=headers,
            json={
                "tenant_id": tenant["tenant_id"],
                "entity_id": first_entity["entity_id"],
                "period_start": "2025-04-01",
                "period_end": "2026-03-31",
                "created_by": admin["user_id"],
            },
        ).json()
        client.post(
            f"/engine/engagements/{first_engagement['engagement_id']}/assign",
            headers=headers,
            json={"tenant_id": tenant["tenant_id"], "processor_id": processor["user_id"]},
        )
        client.post(
            "/engine/engagements",
            headers=headers,
            json={
                "tenant_id": tenant["tenant_id"],
                "entity_id": second_entity["entity_id"],
                "period_start": "2025-04-01",
                "period_end": "2026-03-31",
                "created_by": admin["user_id"],
            },
        )
        response = client.get(
            "/engine/engagements",
            headers={"X-User-Id": processor["user_id"]},
            params={"tenant_id": tenant["tenant_id"]},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert [row["engagement_id"] for row in response.json()] == [first_engagement["engagement_id"]]


def _session() -> Session:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def test_entity_constitution_is_validated() -> None:
    session = _session()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        tenant_response = client.post("/engine/tenants", json={"firm_name": "Constitution Firm"})
        user_response = client.post(
            "/engine/users",
            json={
                "tenant_id": tenant_response.json()["tenant_id"],
                "email": "admin@example.test",
                "name": "Firm Admin",
                "role": "firm_admin",
            },
        )
        headers = {"X-User-Id": user_response.json()["user_id"]}
        tenant_id = tenant_response.json()["tenant_id"]

        llp_response = client.post(
            "/engine/entities",
            headers=headers,
            json={
                "tenant_id": tenant_id,
                "name": "M/s Alpha LLP",
                "constitution": "LLP",
            },
        )
        full_llp_response = client.post(
            "/engine/entities",
            headers=headers,
            json={
                "tenant_id": tenant_id,
                "name": "M/s Beta LLP",
                "constitution": "LIMITED_LIABILITY_PARTNERSHIP",
            },
        )
        invalid_response = client.post(
            "/engine/entities",
            headers=headers,
            json={
                "tenant_id": tenant_id,
                "name": "M/s Invalid",
                "constitution": "PRIVATE_LIMITED",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert llp_response.status_code == 201
    assert full_llp_response.status_code == 201
    assert invalid_response.status_code == 422


def test_tenant_id_is_derived_from_token_when_omitted() -> None:
    session = _session()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        tenant = client.post("/engine/tenants", json={"firm_name": "Firm A"}).json()
        admin = client.post(
            "/engine/users",
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "admin@example.test",
                "name": "Admin",
                "role": "firm_admin",
            },
        ).json()
        headers = {"X-User-Id": admin["user_id"]}
        entity = client.post(
            "/engine/entities",
            headers=headers,
            json={
                "name": "Token Scoped Client",
                "constitution": "OTHER",
            },
        )
        entities = client.get("/engine/entities", headers=headers)
        engagement = client.post(
            "/engine/engagements",
            headers=headers,
            json={
                "entity_id": entity.json()["entity_id"],
                "period_start": "2025-04-01",
                "period_end": "2026-03-31",
                "created_by": admin["user_id"],
            },
        )
        engagements = client.get("/engine/engagements", headers=headers)
    finally:
        app.dependency_overrides.clear()

    assert entity.status_code == 201
    assert entity.json()["tenant_id"] == tenant["tenant_id"]
    assert entities.status_code == 200
    assert [item["name"] for item in entities.json()] == ["Token Scoped Client"]
    assert engagement.status_code == 201
    assert engagement.json()["tenant_id"] == tenant["tenant_id"]
    assert engagements.status_code == 200
    assert len(engagements.json()) == 1


def test_authenticated_management_requires_no_tenant_input() -> None:
    session = _session()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        tenant = client.post("/engine/tenants", json={"firm_name": "Firm A"}).json()
        admin = client.post(
            "/engine/users",
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "admin@example.test",
                "name": "Admin",
                "role": "firm_admin",
            },
        ).json()
        headers = {"X-User-Id": admin["user_id"]}
        entities = client.get(
            "/engine/entities",
            headers=headers,
        )
        created = client.post(
            "/engine/entities",
            headers=headers,
            json={
                "name": "Authenticated Client",
                "constitution": "OTHER",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert entities.status_code == 200
    assert created.status_code == 201
    assert created.json()["tenant_id"] == tenant["tenant_id"]


def test_setup_api_accepts_jwt_bearer_token_for_entity_creation() -> None:
    session = _session()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        tenant_response = client.post("/engine/tenants", json={"firm_name": "JWT Test Firm"})
        user_response = client.post(
            "/engine/users",
            json={
                "tenant_id": tenant_response.json()["tenant_id"],
                "email": "jwt-admin@example.test",
                "name": "JWT Admin",
                "role": "firm_admin",
            },
        )
        user = session.get(User, UUID(user_response.json()["user_id"]))
        assert user is not None
        entity_response = client.post(
            "/engine/entities",
            headers={"Authorization": f"Bearer {create_access_token(user)}"},
            json={
                "tenant_id": tenant_response.json()["tenant_id"],
                "name": "M/s JWT Traders",
                "constitution": "PROPRIETORSHIP",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert entity_response.status_code == 201
    assert entity_response.json()["name"] == "M/s JWT Traders"


def test_management_api_updates_and_archives_client_engagements_safely() -> None:
    session = _session()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        tenant = client.post("/engine/tenants", json={"firm_name": "Managed Firm"}).json()
        admin = client.post(
            "/engine/users",
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "admin@managed.test",
                "name": "Admin",
                "role": "firm_admin",
            },
        ).json()
        headers = {"X-User-Id": admin["user_id"]}
        entity = client.post(
            "/engine/entities",
            headers=headers,
            json={
                "name": "Managed Client",
                "constitution": "PROPRIETORSHIP",
                "pan": "abcde1234f",
                "address": "Kochi, Kerala",
            },
        )
        engagement_payload = {
            "entity_id": entity.json()["entity_id"],
            "period_start": "2025-04-01",
            "period_end": "2026-03-31",
            "created_by": admin["user_id"],
        }
        engagement = client.post(
            "/engine/engagements",
            headers=headers,
            json=engagement_payload,
        )
        duplicate = client.post(
            "/engine/engagements",
            headers=headers,
            json=engagement_payload,
        )
        client_archive_blocked = client.patch(
            f"/engine/entities/{entity.json()['entity_id']}",
            headers=headers,
            json={"is_active": False},
        )
        archived_engagement = client.patch(
            f"/engine/engagements/{engagement.json()['engagement_id']}",
            headers=headers,
            json={"is_active": False},
        )
        engagements_after_archive = client.get("/engine/engagements", headers=headers)
        archived_client = client.patch(
            f"/engine/entities/{entity.json()['entity_id']}",
            headers=headers,
            json={"is_active": False},
        )
        archived_records = client.get(
            "/engine/engagements?include_archived=true",
            headers=headers,
        )
        restore_engagement_blocked = client.patch(
            f"/engine/engagements/{engagement.json()['engagement_id']}",
            headers=headers,
            json={"is_active": True},
        )
        restored_client = client.patch(
            f"/engine/entities/{entity.json()['entity_id']}",
            headers=headers,
            json={"is_active": True},
        )
        restored_engagement = client.patch(
            f"/engine/engagements/{engagement.json()['engagement_id']}",
            headers=headers,
            json={"is_active": True},
        )
    finally:
        app.dependency_overrides.clear()

    assert entity.status_code == 201
    assert entity.json()["pan"] == "ABCDE1234F"
    assert entity.json()["address"] == "Kochi, Kerala"
    assert entity.json()["is_active"] is True
    assert engagement.status_code == 201
    assert engagement.json()["is_active"] is True
    assert duplicate.status_code == 409
    assert client_archive_blocked.status_code == 409
    assert archived_engagement.status_code == 200
    assert archived_engagement.json()["is_active"] is False
    assert engagements_after_archive.json() == []
    assert archived_client.status_code == 200
    assert archived_client.json()["is_active"] is False
    assert len(archived_records.json()) == 1
    assert archived_records.json()[0]["is_active"] is False
    assert restore_engagement_blocked.status_code == 409
    assert restored_client.json()["is_active"] is True
    assert restored_engagement.json()["is_active"] is True


def test_management_api_clears_assignments_and_protects_assigned_users() -> None:
    session = _session()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        tenant = client.post("/engine/tenants", json={"firm_name": "Assignment Firm"}).json()
        admin = client.post(
            "/engine/users",
            json={
                "tenant_id": tenant["tenant_id"],
                "email": "admin@assignment.test",
                "name": "Admin",
                "role": "firm_admin",
            },
        ).json()
        headers = {"X-User-Id": admin["user_id"]}
        processor = client.post(
            "/engine/users",
            headers=headers,
            json={
                "email": "processor@assignment.test",
                "name": "Processor",
                "role": "processor",
            },
        ).json()
        reviewer = client.post(
            "/engine/users",
            headers=headers,
            json={
                "email": "reviewer@assignment.test",
                "name": "Reviewer",
                "role": "reviewer",
            },
        ).json()
        entity = client.post(
            "/engine/entities",
            headers=headers,
            json={"name": "Assignment Client", "constitution": "OTHER"},
        ).json()
        engagement = client.post(
            "/engine/engagements",
            headers=headers,
            json={
                "entity_id": entity["entity_id"],
                "period_start": "2025-04-01",
                "period_end": "2026-03-31",
                "created_by": admin["user_id"],
            },
        ).json()
        assigned = client.post(
            f"/engine/engagements/{engagement['engagement_id']}/assign",
            headers=headers,
            json={
                "processor_id": processor["user_id"],
                "reviewer_id": reviewer["user_id"],
            },
        )
        deactivate_assigned = client.patch(
            f"/engine/tenants/{tenant['tenant_id']}/users/{processor['user_id']}",
            headers=headers,
            json={"is_active": False},
        )
        cleared = client.post(
            f"/engine/engagements/{engagement['engagement_id']}/assign",
            headers=headers,
            json={"processor_id": None, "reviewer_id": None},
        )
        deactivated = client.patch(
            f"/engine/tenants/{tenant['tenant_id']}/users/{processor['user_id']}",
            headers=headers,
            json={"is_active": False},
        )
    finally:
        app.dependency_overrides.clear()

    assert assigned.status_code == 200
    assert deactivate_assigned.status_code == 409
    assert cleared.status_code == 200
    assert cleared.json()["assigned_processor_id"] is None
    assert cleared.json()["assigned_reviewer_id"] is None
    assert deactivated.status_code == 200
    assert deactivated.json()["is_active"] is False
