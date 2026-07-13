import pytest
from pydantic import ValidationError

from app.core.config import DEFAULT_LOCAL_SECRET_KEY, Settings
from app.persistence.session import _sqlalchemy_database_url

PROD_ALLOWED_HOSTS = ["fs.example.test"]


def test_deployment_environment_rejects_default_secret_key() -> None:
    with pytest.raises(ValidationError, match="SECRET_KEY must be set"):
        Settings(app_env="production", secret_key=DEFAULT_LOCAL_SECRET_KEY)


def test_local_environment_allows_default_secret_key() -> None:
    settings = Settings(app_env="local", secret_key=DEFAULT_LOCAL_SECRET_KEY)

    assert settings.secret_key == DEFAULT_LOCAL_SECRET_KEY


def test_deployment_environment_rejects_local_database_url() -> None:
    with pytest.raises(ValidationError, match="DATABASE_URL must not use local development"):
        Settings(app_env="production", secret_key="deployment-specific-secret")


def test_deployment_environment_rejects_localhost_cors_origins() -> None:
    with pytest.raises(ValidationError, match="CORS_ALLOWED_ORIGINS must not include localhost"):
        Settings(
            app_env="production",
            allowed_hosts=PROD_ALLOWED_HOSTS,
            cors_allowed_origins=["http://localhost:5173"],
            database_url="postgresql+psycopg://nce:strong-password@postgres:5432/nce_fs_engine",
            secret_key="deployment-specific-secret",
        )


def test_deployment_environment_rejects_wildcard_cors_origins() -> None:
    with pytest.raises(ValidationError, match="CORS_ALLOWED_ORIGINS must not include wildcard"):
        Settings(
            app_env="production",
            allowed_hosts=PROD_ALLOWED_HOSTS,
            cors_allowed_origins=["*"],
            database_url="postgresql+psycopg://nce:strong-password@postgres:5432/nce_fs_engine",
            secret_key="deployment-specific-secret",
        )


def test_deployment_environment_rejects_default_allowed_hosts() -> None:
    with pytest.raises(ValidationError, match="ALLOWED_HOSTS must not include local"):
        Settings(
            app_env="production",
            cors_allowed_origins=["https://fs.example.test"],
            database_url="postgresql+psycopg://nce:strong-password@postgres:5432/nce_fs_engine",
            secret_key="deployment-specific-secret",
        )


def test_deployment_environment_rejects_wildcard_allowed_hosts() -> None:
    with pytest.raises(ValidationError, match="ALLOWED_HOSTS must not include wildcard"):
        Settings(
            app_env="production",
            allowed_hosts=["*"],
            cors_allowed_origins=["https://fs.example.test"],
            database_url="postgresql+psycopg://nce:strong-password@postgres:5432/nce_fs_engine",
            secret_key="deployment-specific-secret",
        )


def test_cors_allowed_origins_accepts_bom_prefixed_json_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", '\ufeff["https://nce-fs-engine.vercel.app"]')

    settings = Settings()

    assert settings.cors_allowed_origins == ["https://nce-fs-engine.vercel.app"]


def test_deployment_environment_rejects_local_s3_credentials() -> None:
    with pytest.raises(ValidationError, match="S3_ACCESS_KEY_ID must be set"):
        Settings(
            app_env="production",
            allowed_hosts=PROD_ALLOWED_HOSTS,
            cors_allowed_origins=["https://fs.example.test"],
            database_url="postgresql+psycopg://nce:strong-password@postgres:5432/nce_fs_engine",
            object_storage_backend="s3",
            s3_access_key_id="nce_minio",
            s3_secret_access_key="strong-secret",
            s3_bucket="nce-fs-engine-production",
            secret_key="deployment-specific-secret",
        )


def test_deployment_environment_accepts_explicit_production_settings() -> None:
    settings = Settings(
        app_env="production",
        allowed_hosts=PROD_ALLOWED_HOSTS,
        cors_allowed_origins=["https://fs.example.test"],
        database_url="postgresql+psycopg://nce:strong-password@postgres:5432/nce_fs_engine",
        object_storage_backend="s3",
        s3_access_key_id="prod-access-key",
        s3_secret_access_key="prod-secret-key",
        s3_bucket="nce-fs-engine-production",
        secret_key="deployment-specific-secret",
    )

    assert settings.openapi_docs_enabled is False


def test_deployment_environment_rejects_non_https_supabase_url() -> None:
    with pytest.raises(ValidationError, match="SUPABASE_URL must be set to a production HTTPS"):
        Settings(
            app_env="production",
            allowed_hosts=PROD_ALLOWED_HOSTS,
            cors_allowed_origins=["https://fs.example.test"],
            database_url="postgresql+psycopg://nce:strong-password@postgres:5432/nce_fs_engine",
            object_storage_backend="supabase",
            secret_key="deployment-specific-secret",
            supabase_service_role_key="service-role-key",
            supabase_url="http://project.supabase.co",
        )


def test_render_postgres_urls_use_installed_psycopg_driver() -> None:
    assert (
        _sqlalchemy_database_url("postgres://user:pass@host:5432/db")
        == "postgresql+psycopg://user:pass@host:5432/db"
    )
    assert (
        _sqlalchemy_database_url("postgresql://user:pass@host:5432/db")
        == "postgresql+psycopg://user:pass@host:5432/db"
    )
