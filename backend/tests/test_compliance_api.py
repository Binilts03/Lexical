from collections.abc import Iterator
from datetime import date
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.auth import create_access_token
from app.main import app
from app.persistence.models import Base, ClientEntity, Engagement, Tenant, User
from app.persistence.session import get_session


def test_compliance_profile_api_persists_signatory_udin_and_msme_fields() -> None:
    session = _session()
    tenant_id, user_id, engagement_id = _seed_engagement(session)

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        put_response = client.put(
            f"/engine/engagements/{engagement_id}/compliance-profile",
            headers={"X-User-Id": str(user_id)},
            json={
                "tenant_id": str(tenant_id),
                "entity_signatory_name": "Ram Kumar",
                "entity_signatory_designation": "Proprietor",
                "entity_signing_place": "Kochi",
                "entity_signing_date": "2026-06-05",
                "ca_name": "CA Reviewer",
                "ca_membership_number": "123456",
                "firm_registration_number": "654321W",
                "ca_signing_place": "Kochi",
                "ca_signing_date": "2026-06-05",
                "udin": "26012345BGABCDE1234",
                "msme_no_amounts_due": True,
                "msme_principal_outstanding": "0.00",
                "msme_interest_outstanding": "0.00",
            },
        )
        get_response = client.get(
            f"/engine/engagements/{engagement_id}/compliance-profile",
            headers={"X-User-Id": str(user_id)},
            params={"tenant_id": str(tenant_id)},
        )
    finally:
        app.dependency_overrides.clear()

    assert put_response.status_code == 200
    assert put_response.json()["udin"] == "26012345BGABCDE1234"
    assert put_response.json()["msme_no_amounts_due"] is True
    assert get_response.status_code == 200
    assert get_response.json()["ca_membership_number"] == "123456"


def _seed_engagement(session: Session):
    tenant_id = uuid4()
    user_id = uuid4()
    entity_id = uuid4()
    engagement_id = uuid4()
    session.add(Tenant(tenant_id=tenant_id, firm_name="NCE Test Firm"))
    session.add(
        User(
            user_id=user_id,
            tenant_id=tenant_id,
            email="ca@example.test",
            name="CA Reviewer",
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
        )
    )
    session.commit()
    return tenant_id, user_id, engagement_id


def _session() -> Session:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def test_compliance_profile_api_accepts_jwt_bearer_token() -> None:
    session = _session()
    tenant_id, user_id, engagement_id = _seed_engagement(session)
    user = session.get(User, user_id)
    assert user is not None

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        put_response = TestClient(app).put(
            f"/engine/engagements/{engagement_id}/compliance-profile",
            headers={"Authorization": f"Bearer {create_access_token(user)}"},
            json={
                "tenant_id": str(tenant_id),
                "entity_signatory_name": "Ram Kumar",
                "entity_signatory_designation": "Proprietor",
                "entity_signing_place": "Kochi",
                "entity_signing_date": "2026-06-05",
                "ca_name": "CA Reviewer",
                "ca_membership_number": "123456",
                "firm_registration_number": "654321W",
                "ca_signing_place": "Kochi",
                "ca_signing_date": "2026-06-05",
                "udin": "26012345BGABCDE1234",
                "msme_no_amounts_due": True,
                "msme_principal_outstanding": "0.00",
                "msme_interest_outstanding": "0.00",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert put_response.status_code == 200
    assert put_response.json()["udin"] == "26012345BGABCDE1234"
