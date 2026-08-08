from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.auth import create_access_token
from app.main import app
from app.persistence.models import (
    Base,
    ClientEntity,
    Engagement,
    EngagementStatus,
    LedgerClassification,
    NormalizedLedger,
    RawIngestion,
    SourceChannel,
    Tenant,
    User,
)
from app.persistence.session import get_session


def test_classification_api_generates_review_rows_and_persists_manual_override() -> None:
    session = _session()
    tenant_id, user_id, engagement_id, ingestion_id = _seed_engagement_with_ingestion(session)
    ledger_id = _add_ledger(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion_id,
        ledger_name="Founder suspense",
        source_parent_group="Custom Group",
        closing_balance=Decimal("250.00"),
    ).ledger_id
    session.commit()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        generate_response = client.post(
            f"/engine/engagements/{engagement_id}/classifications/generate",
            headers={"X-User-Id": str(user_id)},
            data={"tenant_id": str(tenant_id)},
        )
        override_response = client.patch(
            f"/engine/engagements/{engagement_id}/classifications/{ledger_id}",
            headers={"X-User-Id": str(user_id)},
            json={
                "tenant_id": str(tenant_id),
                "icai_note": "NOTE_18_OTHER_CURRENT_ASSETS",
                "icai_subclassification": "OTHER_ADVANCES",
                "reason": "Reviewed supporting schedule.",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert generate_response.status_code == 200
    assert generate_response.json()["unclassified_balance"] == "250.00"
    assert generate_response.json()["classifications"][0]["icai_note"] == "UNCLASSIFIED"
    assert override_response.status_code == 200
    assert override_response.json()["classification_source"] == "USER_MANUAL"
    assert override_response.json()["confirmed"] is False
    assert override_response.json()["requires_review"] is True
    persisted = session.scalar(select(LedgerClassification))
    assert persisted is not None
    assert persisted.reviewed_by is None


def test_classification_api_rejects_manual_override_by_unassigned_processor() -> None:
    session = _session()
    tenant_id, _user_id, engagement_id, ingestion_id = _seed_engagement_with_ingestion(session)
    processor_id = uuid4()
    session.add(
        User(
            user_id=processor_id,
            tenant_id=tenant_id,
            email="processor@example.test",
            name="Processor",
            role="processor",
        )
    )
    ledger_id = _add_ledger(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion_id,
        ledger_name="Founder suspense",
        source_parent_group="Custom Group",
        closing_balance=Decimal("250.00"),
    ).ledger_id
    session.commit()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        client.post(
            f"/engine/engagements/{engagement_id}/classifications/generate",
            headers={"X-User-Id": str(processor_id)},
            data={"tenant_id": str(tenant_id)},
        )
        response = client.patch(
            f"/engine/engagements/{engagement_id}/classifications/{ledger_id}",
            headers={"X-User-Id": str(processor_id)},
            json={
                "tenant_id": str(tenant_id),
                "icai_note": "NOTE_18_OTHER_CURRENT_ASSETS",
                "icai_subclassification": "OTHER_ADVANCES",
                "reason": "Reviewed supporting schedule.",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 403
    assert "assigned processor" in response.json()["detail"]


def test_classification_api_rejects_unknown_manual_note_code() -> None:
    session = _session()
    tenant_id, user_id, engagement_id, ingestion_id = _seed_engagement_with_ingestion(session)
    ledger_id = _add_ledger(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion_id,
        ledger_name="Founder suspense",
        source_parent_group="Custom Group",
        closing_balance=Decimal("250.00"),
    ).ledger_id
    session.commit()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        client.post(
            f"/engine/engagements/{engagement_id}/classifications/generate",
            headers={"X-User-Id": str(user_id)},
            data={"tenant_id": str(tenant_id)},
        )
        response = client.patch(
            f"/engine/engagements/{engagement_id}/classifications/{ledger_id}",
            headers={"X-User-Id": str(user_id)},
            json={
                "tenant_id": str(tenant_id),
                "icai_note": "BAD_NOTE",
                "icai_subclassification": "OTHER_ADVANCES",
                "reason": "Reviewed supporting schedule.",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422
    assert "Unsupported ICAI note code" in response.json()["detail"]


def test_classification_review_queue_and_approval_resolve_suggested_mapping() -> None:
    session = _session()
    tenant_id, user_id, engagement_id, ingestion_id = _seed_engagement_with_ingestion(session)
    reviewer_id = _assign_reviewer(session, tenant_id=tenant_id, engagement_id=engagement_id)
    ledger_id = _add_ledger(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion_id,
        ledger_name="Salary expense",
        source_parent_group="Custom Group",
        closing_balance=Decimal("-250.00"),
    ).ledger_id
    session.commit()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        client.post(
            f"/engine/engagements/{engagement_id}/classifications/generate",
            headers={"X-User-Id": str(user_id)},
            data={"tenant_id": str(tenant_id)},
        )
        queue_response = client.get(
            f"/engine/engagements/{engagement_id}/classifications/review-queue",
            headers={"X-User-Id": str(user_id)},
            params={"tenant_id": str(tenant_id)},
        )
        approve_response = client.post(
            f"/engine/engagements/{engagement_id}/classifications/{ledger_id}/approve",
            headers={"X-User-Id": str(reviewer_id)},
            json={
                "tenant_id": str(tenant_id),
                "reason": "Reviewer checked cash ledger grouping against source package.",
            },
        )
        cleared_queue_response = client.get(
            f"/engine/engagements/{engagement_id}/classifications/review-queue",
            headers={"X-User-Id": str(user_id)},
            params={"tenant_id": str(tenant_id)},
        )
    finally:
        app.dependency_overrides.clear()

    assert queue_response.status_code == 200
    assert queue_response.json()[0]["ledger_name"] == "Salary expense"
    assert queue_response.json()[0]["icai_note"] == "NOTE_23_EMPLOYEE_BENEFITS"
    assert queue_response.json()[0]["requires_review"] is True
    assert approve_response.status_code == 200
    assert approve_response.json()["confirmed"] is True
    assert approve_response.json()["requires_review"] is False
    assert approve_response.json()["reviewed_by"] == str(reviewer_id)
    assert cleared_queue_response.json() == []
    persisted = session.scalar(select(LedgerClassification))
    assert persisted is not None
    assert persisted.icai_note == "NOTE_23_EMPLOYEE_BENEFITS"
    assert persisted.classification_source.value == "KEYWORD"


def test_classification_approval_rejects_unclassified_mapping() -> None:
    session = _session()
    tenant_id, user_id, engagement_id, ingestion_id = _seed_engagement_with_ingestion(session)
    reviewer_id = _assign_reviewer(session, tenant_id=tenant_id, engagement_id=engagement_id)
    ledger_id = _add_ledger(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion_id,
        ledger_name="Founder suspense",
        source_parent_group="Custom Group",
        closing_balance=Decimal("250.00"),
    ).ledger_id
    session.commit()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        client.post(
            f"/engine/engagements/{engagement_id}/classifications/generate",
            headers={"X-User-Id": str(user_id)},
            data={"tenant_id": str(tenant_id)},
        )
        response = client.post(
            f"/engine/engagements/{engagement_id}/classifications/{ledger_id}/approve",
            headers={"X-User-Id": str(reviewer_id)},
            json={
                "tenant_id": str(tenant_id),
                "reason": "Cannot approve an unclassified row.",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422
    assert "must be overridden" in response.json()["detail"]


def test_classification_review_mutations_reject_approved_engagement() -> None:
    session = _session()
    tenant_id, user_id, engagement_id, ingestion_id = _seed_engagement_with_ingestion(session)
    reviewer_id = _assign_reviewer(session, tenant_id=tenant_id, engagement_id=engagement_id)
    ledger_id = _add_ledger(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion_id,
        ledger_name="Salary expense",
        source_parent_group="Custom Group",
        closing_balance=Decimal("-250.00"),
    ).ledger_id
    session.commit()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        client.post(
            f"/engine/engagements/{engagement_id}/classifications/generate",
            headers={"X-User-Id": str(user_id)},
            data={"tenant_id": str(tenant_id)},
        )
        engagement = session.get(Engagement, engagement_id)
        assert engagement is not None
        engagement.status = EngagementStatus.APPROVED
        engagement.approved_by = user_id
        session.commit()
        approve_response = client.post(
            f"/engine/engagements/{engagement_id}/classifications/{ledger_id}/approve",
            headers={"X-User-Id": str(reviewer_id)},
            json={
                "tenant_id": str(tenant_id),
                "reason": "Reviewer checked source package.",
            },
        )
        override_response = client.patch(
            f"/engine/engagements/{engagement_id}/classifications/{ledger_id}",
            headers={"X-User-Id": str(user_id)},
            json={
                "tenant_id": str(tenant_id),
                "icai_note": "NOTE_23_EMPLOYEE_BENEFITS",
                "icai_subclassification": None,
                "reason": "Manual correction after review.",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert approve_response.status_code == 409
    assert override_response.status_code == 409


def _seed_engagement_with_ingestion(session: Session) -> tuple[UUID, UUID, UUID, UUID]:
    tenant_id = uuid4()
    user_id = uuid4()
    entity_id = uuid4()
    engagement_id = uuid4()
    ingestion_id = uuid4()
    session.add(Tenant(tenant_id=tenant_id, firm_name="NCE Test Firm"))
    session.add(
        User(
            user_id=user_id,
            tenant_id=tenant_id,
            email="ca@example.test",
            name="CA",
            role="firm_admin",
        )
    )
    session.add(
        ClientEntity(
            entity_id=entity_id,
            tenant_id=tenant_id,
            name="M/s Ram Traders",
            constitution="PROPRIETORSHIP",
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
            assigned_processor_id=user_id,
        )
    )
    session.add(
        RawIngestion(
            ingestion_id=ingestion_id,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            source_channel=SourceChannel.CSV,
            status="VALIDATED",
            file_name="trial-balance.csv",
            object_key="raw/trial-balance.csv",
            sha256_hex="0" * 64,
            byte_size=128,
            imported_by=user_id,
        )
    )
    session.commit()
    return tenant_id, user_id, engagement_id, ingestion_id


def _assign_reviewer(session: Session, *, tenant_id: UUID, engagement_id: UUID) -> UUID:
    reviewer_id = uuid4()
    session.add(
        User(
            user_id=reviewer_id,
            tenant_id=tenant_id,
            email=f"{reviewer_id}@example.test",
            name="Reviewer",
            role="reviewer",
        )
    )
    engagement = session.get(Engagement, engagement_id)
    assert engagement is not None
    engagement.assigned_reviewer_id = reviewer_id
    session.flush()
    return reviewer_id


def _add_ledger(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
    ingestion_id: UUID,
    ledger_name: str,
    source_parent_group: str,
    closing_balance: Decimal,
) -> NormalizedLedger:
    ledger = NormalizedLedger(
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion_id,
        ledger_name=ledger_name,
        source_parent_group=source_parent_group,
        source_account_type=None,
        opening_balance=None,
        closing_balance=closing_balance,
    )
    session.add(ledger)
    session.flush()
    return ledger


def _session() -> Session:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def test_classification_api_accepts_jwt_bearer_token_for_generation() -> None:
    session = _session()
    tenant_id, user_id, engagement_id, ingestion_id = _seed_engagement_with_ingestion(session)
    _add_ledger(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion_id,
        ledger_name="Founder suspense",
        source_parent_group="Custom Group",
        closing_balance=Decimal("250.00"),
    )
    session.commit()
    user = session.get(User, user_id)
    assert user is not None

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        generate_response = TestClient(app).post(
            f"/engine/engagements/{engagement_id}/classifications/generate",
            headers={"Authorization": f"Bearer {create_access_token(user)}"},
            data={"tenant_id": str(tenant_id)},
        )
    finally:
        app.dependency_overrides.clear()

    assert generate_response.status_code == 200
    assert generate_response.json()["unclassified_balance"] == "250.00"
