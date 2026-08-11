from collections.abc import Iterator
from datetime import date
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.auth import create_access_token
from app.main import app
from app.persistence.models import Base, ClientEntity, Engagement, Tenant, User, UserRole
from app.persistence.session import get_session


def test_retired_multipart_validation_routes_require_auth_and_return_gone() -> None:
    session, user = _seed()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        anonymous = client.post("/engine/imports/excel-csv/validate")
        headers = {"Authorization": f"Bearer {create_access_token(user)}"}
        excel = client.post("/engine/imports/excel-csv/validate", headers=headers)
        tally = client.post("/engine/imports/tally/validate", headers=headers)
    finally:
        app.dependency_overrides.clear()

    assert anonymous.status_code == 401
    assert excel.status_code == 410
    assert tally.status_code == 410
    assert "Source Analysis" in excel.json()["detail"]


def test_retired_validation_routes_have_no_multipart_request_schema() -> None:
    schema = app.openapi()
    for path in ("/engine/imports/excel-csv/validate", "/engine/imports/tally/validate"):
        assert "requestBody" not in schema["paths"][path]["post"]


def test_zoho_authorize_url_requires_authentication() -> None:
    response = TestClient(app).get("/engine/zoho/oauth/authorize-url")
    assert response.status_code == 401


def _seed() -> tuple[Session, User]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    tenant_id, user_id, entity_id = uuid4(), uuid4(), uuid4()
    user = User(
        user_id=user_id,
        tenant_id=tenant_id,
        email="retired-import@example.test",
        name="Retired Import",
        role=UserRole.PROCESSOR,
    )
    session.add_all(
        [
            Tenant(tenant_id=tenant_id, firm_name="Retired Import Firm"),
            user,
            ClientEntity(
                entity_id=entity_id,
                tenant_id=tenant_id,
                name="Retired Import Entity",
                constitution="PROPRIETORSHIP",
            ),
            Engagement(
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
    return session, user
