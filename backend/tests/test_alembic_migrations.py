import runpy
from pathlib import Path

from alembic.config import Config
from sqlalchemy import create_engine, inspect

from alembic import command
from app.persistence.models import Base

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"


def test_alembic_upgrade_head_creates_foundation_tables(tmp_path: Path) -> None:
    database_path = tmp_path / "migration-smoke.db"
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")

    command.upgrade(config, "head")

    engine = create_engine(f"sqlite:///{database_path}")
    tables = set(inspect(engine).get_table_names())
    assert {
        "tenants",
        "users",
        "client_entities",
        "engagements",
        "engagement_workflow_events",
        "raw_ingestions",
        "zoho_oauth_states",
        "raw_ingestion_source_files",
        "normalized_ledgers",
        "bill_outstanding_records",
        "stock_summary_records",
        "zoho_asset_reference_records",
        "ledger_classifications",
        "import_issue_records",
        "generated_exports",
        "engagement_compliance_profiles",
        "refresh_token_sessions",
        "billing_orders",
        "razorpay_webhook_events",
        "comparative_source_versions",
    }.issubset(tables)
    generated_exports_columns = {
        column["name"] for column in inspect(engine).get_columns("generated_exports")
    }
    assert {
        "sha256_hex",
        "canonical_state_sha256",
        "source_package_sha256",
    }.issubset(generated_exports_columns)
    assert "statement_basis" in {
        column["name"] for column in inspect(engine).get_columns("engagements")
    }
    raw_ingestion_columns = {
        column["name"]: column for column in inspect(engine).get_columns("raw_ingestions")
    }
    assert {
        "analysis_id",
        "source_purpose",
        "source_format",
        "parser_version",
        "normalized_sha256_hex",
        "raw_purged_at",
        "confirmed_by",
        "confirmed_at",
    }.issubset(raw_ingestion_columns)
    assert raw_ingestion_columns["file_name"]["nullable"] is True
    assert raw_ingestion_columns["object_key"]["nullable"] is True
    assert raw_ingestion_columns["sha256_hex"]["nullable"] is True
    assert raw_ingestion_columns["byte_size"]["nullable"] is True
    comparative_columns = {
        column["name"] for column in inspect(engine).get_columns("comparative_source_versions")
    }
    assert {
        "analysis_id",
        "tenant_id",
        "engagement_id",
        "version_number",
        "source_format",
        "normalized_sha256_hex",
        "expected_period_start",
        "expected_period_end",
        "selected_period_start",
        "selected_period_end",
        "facts_json",
        "validations_json",
        "declaration",
        "status",
        "prepared_by",
        "reviewed_by",
    }.issubset(comparative_columns)
    assert "subscription_ends_at" in {
        column["name"] for column in inspect(engine).get_columns("tenants")
    }
    index_names = {
        index["name"]
        for table in (
            "raw_ingestions",
            "normalized_ledgers",
            "ledger_classifications",
            "bill_outstanding_records",
            "generated_exports",
            "engagement_workflow_events",
            "engagements",
            "billing_orders",
            "refresh_token_sessions",
        )
        for index in inspect(engine).get_indexes(table)
    }
    assert {
        "ix_raw_ingestions_engagement_id",
        "ix_normalized_ledgers_engagement_id",
        "ix_ledger_classifications_engagement_id",
        "ix_bill_outstanding_records_engagement_id",
        "ix_generated_exports_engagement_id",
        "ix_engagement_workflow_events_engagement_id",
        "ix_engagements_tenant_id",
        "ix_billing_orders_tenant_id",
        "ix_refresh_token_sessions_user_active",
    }.issubset(index_names)


def test_supabase_rls_migration_covers_all_public_tables() -> None:
    foundation_migration = runpy.run_path(
        str(BACKEND_DIR / "alembic" / "versions" / "20260701_0003_lock_down_public_tables.py")
    )
    billing_migration = runpy.run_path(
        str(BACKEND_DIR / "alembic" / "versions" / "20260713_0005_razorpay_billing.py")
    )
    source_analysis_migration = runpy.run_path(
        str(BACKEND_DIR / "alembic" / "versions" / "20260810_0009_ephemeral_source_analysis.py")
    )

    assert {
        *foundation_migration["APP_MODEL_TABLES"],
        *billing_migration["APP_MODEL_TABLES"],
        *source_analysis_migration["APP_MODEL_TABLES"],
    } == set(Base.metadata.tables)
    assert set(foundation_migration["PUBLIC_RLS_TABLES"]) == {
        *foundation_migration["APP_MODEL_TABLES"],
        "alembic_version",
    }
    assert foundation_migration["SUPABASE_PUBLIC_ROLES"] == ("anon", "authenticated")
    assert billing_migration["SUPABASE_PUBLIC_ROLES"] == ("anon", "authenticated")
    assert source_analysis_migration["SUPABASE_PUBLIC_ROLES"] == ("anon", "authenticated")
