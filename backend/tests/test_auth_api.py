from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from jose import jwt
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.auth import CSRF_COOKIE_NAME, REFRESH_COOKIE_NAME, hash_password
from app.application.bootstrap import bootstrap_configured_admin
from app.core.config import get_settings
from app.main import app
from app.persistence.models import Base, ClientEntity, Engagement, RefreshTokenSession, Tenant, User
from app.persistence.session import get_session


def test_signup_creates_only_a_firm_account_and_authenticates_it() -> None:
    session = _session()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        response = client.post(
            "/auth/signup",
            json={
                "admin_name": "CA Admin",
                "email": "admin@example.test",
                "firm_name": "Example CA Firm",
                "password": "correct-password",
            },
        )
        tokens = response.json()
        me = client.get(
            "/auth/me",
            headers={"Authorization": f"Bearer {tokens['access_token']}"},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 201
    assert me.status_code == 200
    assert me.json()["firm_name"] == "Example CA Firm"
    assert session.query(Tenant).count() == 1
    assert session.query(User).count() == 1
    assert session.query(ClientEntity).count() == 0
    assert session.query(Engagement).count() == 0


def test_signup_rejects_removed_client_and_engagement_fields() -> None:
    response = TestClient(app).post(
        "/auth/signup",
        json={
            "admin_name": "CA Admin",
            "client_name": "Legacy Client",
            "email": "admin@example.test",
            "firm_name": "Example CA Firm",
            "password": "correct-password",
            "statement_basis": "PROJECTED",
        },
    )

    assert response.status_code == 422


def test_signup_rejects_an_existing_email_without_creating_an_orphan_tenant() -> None:
    session = _session()
    tenant = Tenant(firm_name="Existing Firm")
    session.add(tenant)
    session.flush()
    session.add(
        User(
            tenant_id=tenant.tenant_id,
            email="admin@example.test",
            name="Existing Admin",
            role="firm_admin",
            password_hash=hash_password("correct-password"),
        )
    )
    session.commit()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).post(
            "/auth/signup",
            json={
                "admin_name": "Second Admin",
                "email": "ADMIN@example.test",
                "firm_name": "Second Firm",
                "password": "correct-password",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 409
    assert session.query(Tenant).count() == 1
    assert session.query(User).count() == 1


def test_login_issues_bearer_tokens_and_bearer_token_authorizes_tenant_request() -> None:
    session = _session()
    tenant = Tenant(firm_name="NCE Test Firm")
    session.add(tenant)
    session.flush()
    user = User(
        tenant_id=tenant.tenant_id,
        email="ca@example.test",
        name="CA Reviewer",
        role="firm_admin",
        password_hash=hash_password("correct-password"),
    )
    session.add(user)
    session.commit()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        login_response = client.post(
            "/auth/login",
            json={"email": "ca@example.test", "password": "correct-password"},
        )
        tokens = login_response.json()
        entity_response = client.post(
            "/engine/entities",
            headers={"Authorization": f"Bearer {tokens['access_token']}"},
            json={
                "tenant_id": str(tenant.tenant_id),
                "name": "M/s Ram Traders",
                "constitution": "PROPRIETORSHIP",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert login_response.status_code == 200
    assert tokens["token_type"] == "bearer"
    assert tokens["access_token"]
    assert tokens["csrf_token"]
    assert "refresh_token" not in tokens
    assert REFRESH_COOKIE_NAME in login_response.cookies
    assert CSRF_COOKIE_NAME in login_response.cookies
    assert entity_response.status_code == 201
    assert entity_response.json()["tenant_id"] == str(tenant.tenant_id)


def test_me_returns_current_user_and_firm_context_from_bearer_token() -> None:
    session = _session()
    tenant = Tenant(firm_name="NCE Test Firm")
    session.add(tenant)
    session.flush()
    user = User(
        tenant_id=tenant.tenant_id,
        email="ca@example.test",
        name="CA Reviewer",
        role="firm_admin",
        password_hash=hash_password("correct-password"),
    )
    session.add(user)
    session.commit()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        tokens = client.post(
            "/auth/login",
            json={"email": "ca@example.test", "password": "correct-password"},
        ).json()
        response = client.get(
            "/auth/me", headers={"Authorization": f"Bearer {tokens['access_token']}"}
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json() == {
        "email": "ca@example.test",
        "firm_name": "NCE Test Firm",
        "name": "CA Reviewer",
        "role": "firm_admin",
        "tenant_id": str(tenant.tenant_id),
        "user_id": str(user.user_id),
    }


def test_refresh_rotates_access_token_and_rejects_access_token_in_refresh_endpoint() -> None:
    session = _session()
    tenant = Tenant(firm_name="NCE Test Firm")
    session.add(tenant)
    session.flush()
    session.add(
        User(
            tenant_id=tenant.tenant_id,
            email="ca@example.test",
            name="CA Reviewer",
            role="firm_admin",
            password_hash=hash_password("correct-password"),
        )
    )
    session.commit()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        tokens = client.post(
            "/auth/login",
            json={"email": "ca@example.test", "password": "correct-password"},
        ).json()
        refresh_response = client.post(
            "/auth/refresh",
            headers={"X-CSRF-Token": tokens["csrf_token"]},
            json={},
        )
        rejected_response = client.post(
            "/auth/refresh",
            json={},
        )
    finally:
        app.dependency_overrides.clear()

    assert refresh_response.status_code == 200
    assert refresh_response.json()["token_type"] == "bearer"
    assert refresh_response.json()["access_token"]
    assert refresh_response.json()["csrf_token"]
    assert "refresh_token" not in refresh_response.json()
    assert rejected_response.status_code == 403


def test_refresh_token_reuse_is_rejected_after_rotation() -> None:
    session = _session()
    tenant = Tenant(firm_name="NCE Test Firm")
    session.add(tenant)
    session.flush()
    session.add(
        User(
            tenant_id=tenant.tenant_id,
            email="ca@example.test",
            name="CA Reviewer",
            role="firm_admin",
            password_hash=hash_password("correct-password"),
        )
    )
    session.commit()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        tokens = client.post(
            "/auth/login",
            json={"email": "ca@example.test", "password": "correct-password"},
        ).json()
        stolen_refresh_token = client.cookies.get(REFRESH_COOKIE_NAME)
        stolen_csrf_token = tokens["csrf_token"]
        first_refresh = client.post(
            "/auth/refresh",
            headers={"X-CSRF-Token": tokens["csrf_token"]},
            json={},
        )
        client.cookies.set(REFRESH_COOKIE_NAME, stolen_refresh_token)
        client.cookies.set(CSRF_COOKIE_NAME, stolen_csrf_token)
        reused_refresh = client.post(
            "/auth/refresh",
            headers={"X-CSRF-Token": stolen_csrf_token},
            json={},
        )
    finally:
        app.dependency_overrides.clear()

    assert first_refresh.status_code == 200
    assert reused_refresh.status_code == 401
    token_rows = session.query(RefreshTokenSession).all()
    assert any(row.revoked_at is not None for row in token_rows)
    assert any(row.reuse_detected_at is not None for row in token_rows)


def test_logout_revokes_refresh_token_without_revealing_token_state() -> None:
    session = _session()
    tenant = Tenant(firm_name="NCE Test Firm")
    session.add(tenant)
    session.flush()
    session.add(
        User(
            tenant_id=tenant.tenant_id,
            email="ca@example.test",
            name="CA Reviewer",
            role="firm_admin",
            password_hash=hash_password("correct-password"),
        )
    )
    session.commit()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        tokens = client.post(
            "/auth/login",
            json={"email": "ca@example.test", "password": "correct-password"},
        ).json()
        logout_response = client.post(
            "/auth/logout",
            headers={"X-CSRF-Token": tokens["csrf_token"]},
            json={},
        )
        second_logout_response = client.post(
            "/auth/logout",
            json={},
        )
        refresh_response = client.post(
            "/auth/refresh",
            headers={"X-CSRF-Token": tokens["csrf_token"]},
            json={},
        )
    finally:
        app.dependency_overrides.clear()

    assert logout_response.status_code == 204
    assert second_logout_response.status_code == 204
    assert refresh_response.status_code in {401, 403}
    assert session.query(RefreshTokenSession).one().revoked_at is not None


def test_logout_without_csrf_still_revokes_refresh_cookie_token() -> None:
    session = _session()
    tenant = Tenant(firm_name="NCE Test Firm")
    session.add(tenant)
    session.flush()
    session.add(
        User(
            tenant_id=tenant.tenant_id,
            email="ca@example.test",
            name="CA Reviewer",
            role="firm_admin",
            password_hash=hash_password("correct-password"),
        )
    )
    session.commit()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        client.post(
            "/auth/login",
            json={"email": "ca@example.test", "password": "correct-password"},
        )
        logout_response = client.post("/auth/logout", json={})
    finally:
        app.dependency_overrides.clear()

    assert logout_response.status_code == 204
    assert session.query(RefreshTokenSession).one().revoked_at is not None


def test_login_rejects_bad_password_without_disclosing_account_state() -> None:
    session = _session()
    tenant = Tenant(firm_name="NCE Test Firm")
    session.add(tenant)
    session.flush()
    session.add(
        User(
            tenant_id=tenant.tenant_id,
            email="ca@example.test",
            name="CA Reviewer",
            role="firm_admin",
            password_hash=hash_password("correct-password"),
        )
    )
    session.commit()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).post(
            "/auth/login",
            json={"email": "ca@example.test", "password": "wrong-password"},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid email or password."}


def test_local_x_user_id_fallback_requires_explicit_setting() -> None:
    session = _session()
    tenant = Tenant(firm_name="NCE Test Firm")
    session.add(tenant)
    session.flush()
    user = User(
        tenant_id=tenant.tenant_id,
        email="ca@example.test",
        name="CA Reviewer",
        role="firm_admin",
    )
    session.add(user)
    session.commit()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    settings = get_settings()
    previous = settings.allow_local_header_auth
    settings.allow_local_header_auth = False
    try:
        response = TestClient(app).post(
            "/engine/entities",
            headers={"X-User-Id": str(user.user_id)},
            json={
                "tenant_id": str(tenant.tenant_id),
                "name": "M/s Ram Traders",
                "constitution": "PROPRIETORSHIP",
            },
        )
    finally:
        settings.allow_local_header_auth = previous
        app.dependency_overrides.clear()

    assert response.status_code == 401
    assert response.json() == {"detail": "Missing bearer token."}


def test_bearer_token_rejects_tenant_claim_mismatch() -> None:
    session = _session()
    tenant = Tenant(firm_name="NCE Test Firm")
    session.add(tenant)
    session.flush()
    user = User(
        tenant_id=tenant.tenant_id,
        email="ca@example.test",
        name="CA Reviewer",
        role="firm_admin",
    )
    session.add(user)
    session.commit()
    token = jwt.encode(
        {
            "sub": str(user.user_id),
            "tenant_id": "00000000-0000-0000-0000-000000000000",
            "type": "access",
            "jti": "tenant-mismatch",
        },
        get_settings().secret_key,
        algorithm="HS256",
    )

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).post(
            "/engine/entities",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "tenant_id": str(tenant.tenant_id),
                "name": "M/s Ram Traders",
                "constitution": "PROPRIETORSHIP",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid or expired token."}


def test_bearer_token_requires_expiration_claim() -> None:
    session = _session()
    tenant = Tenant(firm_name="NCE Test Firm")
    session.add(tenant)
    session.flush()
    user = User(
        tenant_id=tenant.tenant_id,
        email="ca@example.test",
        name="CA Reviewer",
        role="firm_admin",
    )
    session.add(user)
    session.commit()
    token = jwt.encode(
        {
            "sub": str(user.user_id),
            "tenant_id": str(tenant.tenant_id),
            "type": "access",
            "jti": "missing-exp",
            "iat": datetime.now(UTC),
        },
        get_settings().secret_key,
        algorithm="HS256",
    )

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).get(
            "/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid or expired token."}


def test_refresh_token_requires_expiration_claim() -> None:
    session = _session()
    tenant = Tenant(firm_name="NCE Test Firm")
    session.add(tenant)
    session.flush()
    user = User(
        tenant_id=tenant.tenant_id,
        email="ca@example.test",
        name="CA Reviewer",
        role="firm_admin",
    )
    session.add(user)
    session.flush()
    token = jwt.encode(
        {
            "sub": str(user.user_id),
            "tenant_id": str(tenant.tenant_id),
            "type": "refresh",
            "jti": "missing-exp-refresh",
            "iat": datetime.now(UTC),
        },
        get_settings().secret_key,
        algorithm="HS256",
    )
    session.add(
        RefreshTokenSession(
            tenant_id=tenant.tenant_id,
            user_id=user.user_id,
            jti_hash="unused",
            expires_at=datetime.now(UTC) + timedelta(days=30),
        )
    )
    session.commit()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        client = TestClient(app)
        client.cookies.set(REFRESH_COOKIE_NAME, token)
        client.cookies.set(CSRF_COOKIE_NAME, "csrf")
        response = client.post(
            "/auth/refresh",
            headers={"X-CSRF-Token": "csrf"},
            json={},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid or expired token."}


def test_local_x_user_id_fallback_works_when_explicitly_enabled() -> None:
    session = _session()
    tenant = Tenant(firm_name="NCE Test Firm")
    session.add(tenant)
    session.flush()
    user = User(
        tenant_id=tenant.tenant_id,
        email="ca-local@example.test",
        name="CA Reviewer",
        role="firm_admin",
    )
    session.add(user)
    session.commit()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).post(
            "/engine/entities",
            headers={"X-User-Id": str(user.user_id)},
            json={
                "tenant_id": str(tenant.tenant_id),
                "name": "M/s Ram Traders",
                "constitution": "PROPRIETORSHIP",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 201


def test_bootstrap_configured_admin_creates_and_updates_firm_admin() -> None:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)

    def override_session() -> Iterator[Session]:
        with session_factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    settings = get_settings()
    previous = {
        "bootstrap_admin_email": settings.bootstrap_admin_email,
        "bootstrap_admin_name": settings.bootstrap_admin_name,
        "bootstrap_admin_password": settings.bootstrap_admin_password,
        "bootstrap_firm_name": settings.bootstrap_firm_name,
    }
    settings.bootstrap_admin_email = "binil@example.test"
    settings.bootstrap_admin_name = "CA Binil Thomas Scaria"
    settings.bootstrap_admin_password = "permanent-admin-password"
    settings.bootstrap_firm_name = "CA Binil Thomas Scaria"
    try:
        bootstrap_configured_admin(settings, session_factory=session_factory)
        bootstrap_configured_admin(settings, session_factory=session_factory)
        response = TestClient(app).post(
            "/auth/login",
            json={"email": "binil@example.test", "password": "permanent-admin-password"},
        )
    finally:
        for key, value in previous.items():
            setattr(settings, key, value)
        app.dependency_overrides.clear()

    assert response.status_code == 200
    with session_factory() as session:
        users = session.query(User).all()
        tenants = session.query(Tenant).all()
    assert len(users) == 1
    assert len(tenants) == 1
    assert users[0].role == "firm_admin"
    assert tenants[0].firm_name == "CA Binil Thomas Scaria"


def test_app_startup_runs_configured_admin_bootstrap(monkeypatch) -> None:
    from app import main as main_module

    calls = []

    def fake_bootstrap(resolved_settings):
        calls.append(resolved_settings)

    monkeypatch.setattr(main_module, "bootstrap_configured_admin", fake_bootstrap)
    with TestClient(app):
        pass

    assert calls == [get_settings()]


def _session() -> Session:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()
