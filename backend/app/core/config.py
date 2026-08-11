from functools import lru_cache
from typing import Any

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic_settings.sources import EnvSettingsSource, PydanticBaseSettingsSource

DEFAULT_LOCAL_SECRET_KEY = "replace-with-a-local-development-secret"


class Settings(BaseSettings):
    service_name: str = "lexical-api"
    app_env: str = "local"
    log_level: str = "info"

    database_url: str = "postgresql+psycopg://nce:nce_dev_password@localhost:5432/nce_fs_engine"
    object_storage_backend: str = "local"
    local_upload_root: str = ".uploads"
    s3_endpoint_url: str = "http://localhost:9000"
    s3_access_key_id: str = "nce_minio"
    s3_secret_access_key: str = "nce_minio_password"
    s3_bucket: str = "nce-fs-engine-local"
    s3_region: str = "ap-south-1"
    supabase_url: str | None = None
    supabase_service_role_key: str | None = None
    supabase_storage_bucket: str = "nce-fs-engine"

    secret_key: str = DEFAULT_LOCAL_SECRET_KEY
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 30
    max_upload_bytes: int = 25_000_000
    max_tally_package_files: int = 5
    max_xml_nodes: int = 250_000
    max_spreadsheet_rows: int = 100_000
    max_spreadsheet_columns: int = 256
    max_spreadsheet_archive_entries: int = 2_000
    max_spreadsheet_uncompressed_bytes: int = 100_000_000
    max_trial_balance_rows: int = 100_000
    max_pdf_pages: int = 200
    source_analysis_expire_minutes: int = 20
    source_analysis_timeout_seconds: int = 30
    allow_local_header_auth: bool = False
    enable_public_signup: bool | None = None
    enable_public_import_validation: bool | None = None
    enable_openapi_docs: bool | None = None
    ingestion_job_stale_minutes: int = 30
    bootstrap_admin_email: str | None = None
    bootstrap_admin_name: str = "CA Binil Thomas Scaria"
    bootstrap_admin_password: str | None = None
    bootstrap_firm_name: str = "CA Binil Thomas Scaria"
    zoho_client_id: str | None = None
    zoho_client_secret: str | None = None
    zoho_redirect_uri: str | None = None
    zoho_accounts_base_url: str = "https://accounts.zoho.in"
    razorpay_key_id: str | None = None
    razorpay_key_secret: str | None = None
    razorpay_webhook_secret: str | None = None
    razorpay_monthly_amount_paise: int = 0
    razorpay_annual_amount_paise: int = 0
    razorpay_currency: str = "INR"
    allowed_hosts: list[str] = ["localhost", "127.0.0.1", "testserver"]
    cors_allowed_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        return (
            init_settings,
            Utf8SigEnvSettingsSource(settings_cls),
            dotenv_settings,
            file_secret_settings,
        )

    @model_validator(mode="after")
    def require_production_safe_settings(self) -> "Settings":
        if self.app_env in {"local", "development", "test"}:
            return self
        if (
            not self.secret_key
            or self.secret_key == DEFAULT_LOCAL_SECRET_KEY
            or self.secret_key.startswith("replace-with-")
        ):
            raise ValueError("SECRET_KEY must be set to a deployment-specific value.")
        if "nce_dev_password" in self.database_url or "@localhost:" in self.database_url:
            raise ValueError(
                "DATABASE_URL must not use local development credentials in production."
            )
        if any(
            origin.startswith("http://localhost") or origin.startswith("http://127.0.0.1")
            for origin in self.cors_allowed_origins
        ):
            raise ValueError(
                "CORS_ALLOWED_ORIGINS must not include localhost origins in production."
            )
        if "*" in self.cors_allowed_origins:
            raise ValueError(
                "CORS_ALLOWED_ORIGINS must not include wildcard origins in production."
            )
        if not self.allowed_hosts:
            raise ValueError("ALLOWED_HOSTS must include the production application host.")
        if "*" in self.allowed_hosts:
            raise ValueError("ALLOWED_HOSTS must not include wildcard hosts in production.")
        if any(host in {"localhost", "127.0.0.1", "testserver"} for host in self.allowed_hosts):
            raise ValueError(
                "ALLOWED_HOSTS must not include local development hosts in production."
            )
        if self.object_storage_backend == "s3":
            if self.s3_access_key_id in {"", "nce_minio"} or self.s3_access_key_id.startswith(
                "replace-with-"
            ):
                raise ValueError("S3_ACCESS_KEY_ID must be set to a production value.")
            if self.s3_secret_access_key in {
                "",
                "nce_minio_password",
            } or self.s3_secret_access_key.startswith("replace-with-"):
                raise ValueError("S3_SECRET_ACCESS_KEY must be set to a production value.")
            if self.s3_bucket in {"", "nce-fs-engine-local"}:
                raise ValueError("S3_BUCKET must be set to a production bucket.")
        if self.object_storage_backend == "supabase":
            if (
                not self.supabase_url
                or "localhost" in self.supabase_url
                or not self.supabase_url.startswith("https://")
            ):
                raise ValueError(
                    "SUPABASE_URL must be set to a production HTTPS Supabase project URL."
                )
            if not self.supabase_service_role_key or self.supabase_service_role_key.startswith(
                "replace-with-"
            ):
                raise ValueError("SUPABASE_SERVICE_ROLE_KEY must be set to a production value.")
            if not self.supabase_storage_bucket:
                raise ValueError("SUPABASE_STORAGE_BUCKET must be set to a production bucket.")
        return self

    @property
    def local_or_test(self) -> bool:
        return self.app_env in {"local", "development", "test"}

    @property
    def public_import_validation_enabled(self) -> bool:
        if self.enable_public_import_validation is not None:
            return self.enable_public_import_validation
        return self.local_or_test

    @property
    def public_signup_enabled(self) -> bool:
        if self.enable_public_signup is not None:
            return self.enable_public_signup
        return self.local_or_test

    @property
    def openapi_docs_enabled(self) -> bool:
        if self.enable_openapi_docs is not None:
            return self.enable_openapi_docs
        return self.local_or_test

    @property
    def razorpay_enabled(self) -> bool:
        return bool(
            self.razorpay_key_id
            and self.razorpay_key_secret
            and self.razorpay_webhook_secret
            and self.razorpay_monthly_amount_paise > 0
            and self.razorpay_annual_amount_paise > 0
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()


class Utf8SigEnvSettingsSource(EnvSettingsSource):
    def decode_complex_value(self, field_name: str, field: Any, value: Any) -> Any:
        if isinstance(value, str):
            value = value.lstrip("\ufeff")
        return super().decode_complex_value(field_name, field, value)
