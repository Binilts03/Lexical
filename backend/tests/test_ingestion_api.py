from collections.abc import Iterator
from datetime import date
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.auth import create_access_token
from app.main import app
from app.persistence.models import (
    Base,
    ClientEntity,
    Engagement,
    IngestionStatus,
    RawIngestion,
    SourceChannel,
    Tenant,
    User,
    UserRole,
)
from app.persistence.session import get_session


def test_legacy_raw_upload_routes_are_gone_without_parsing_a_body() -> None:
    session, user, engagement_id = _seed()
    headers = {"Authorization": f"Bearer {create_access_token(user)}"}

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        single = client.post(
            "/engine/ingestions",
            headers={**headers, "Content-Type": "application/octet-stream"},
            content=b"private-source-sentinel",
        )
        package = client.post(
            "/engine/ingestions/tally-package",
            headers={**headers, "Content-Type": "application/octet-stream"},
            content=b"private-package-sentinel",
        )
    finally:
        app.dependency_overrides.clear()

    assert single.status_code == 410
    assert package.status_code == 410
    assert session.query(RawIngestion).count() == 0
    schema = app.openapi()
    assert "requestBody" not in schema["paths"]["/engine/ingestions"]["post"]
    assert "requestBody" not in schema["paths"]["/engine/ingestions/tally-package"]["post"]


def test_historical_ingestion_read_returns_only_normalized_lineage() -> None:
    session, user, engagement_id = _seed()
    ingestion = RawIngestion(
        tenant_id=user.tenant_id,
        engagement_id=engagement_id,
        source_channel=SourceChannel.EXCEL,
        status=IngestionStatus.VALIDATED,
        source_purpose="CURRENT_TRIAL_BALANCE",
        source_format="XLSX",
        parser_version="source-analysis-v1",
        normalized_sha256_hex="a" * 64,
        imported_by=user.user_id,
    )
    session.add(ingestion)
    session.commit()
    headers = {"Authorization": f"Bearer {create_access_token(user)}"}

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).get(
            f"/engine/ingestions/{ingestion.ingestion_id}",
            params={"engagement_id": str(engagement_id)},
            headers=headers,
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    assert payload["raw_file_retained"] is False
    assert payload["normalized_sha256_hex"] == "a" * 64
    assert not {"file_name", "object_key", "sha256_hex", "byte_size"} & payload.keys()


def _seed() -> tuple[Session, User, UUID]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    tenant_id, user_id, entity_id, engagement_id = uuid4(), uuid4(), uuid4(), uuid4()
    user = User(
        user_id=user_id,
        tenant_id=tenant_id,
        email="normalized-lineage@example.test",
        name="Normalized Lineage",
        role=UserRole.PROCESSOR,
    )
    session.add_all(
        [
            Tenant(tenant_id=tenant_id, firm_name="Normalized Lineage Firm"),
            user,
            ClientEntity(
                entity_id=entity_id,
                tenant_id=tenant_id,
                name="Normalized Lineage Entity",
                constitution="PROPRIETORSHIP",
            ),
            Engagement(
                engagement_id=engagement_id,
                tenant_id=tenant_id,
                entity_id=entity_id,
                period_start=date(2025, 4, 1),
                period_end=date(2026, 3, 31),
                created_by=user_id,
                assigned_processor_id=user_id,
            ),
        ]
    )
    session.commit()
    return session, user, engagement_id
