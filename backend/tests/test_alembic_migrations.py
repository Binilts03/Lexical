from pathlib import Path
import runpy

from sqlalchemy import create_engine, inspect

from alembic import command
from alembic.config import Config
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
    }.issubset(tables)
    generated_exports_columns = {
        column["name"]
        for column in inspect(engine).get_columns("generated_exports")
    }
    assert {
        "sha256_hex",
        "canonical_state_sha256",
        "source_package_sha256",
    }.issubset(generated_exports_columns)


def test_supabase_rls_migration_covers_all_public_tables() -> None:
    migration = runpy.run_path(
        str(BACKEND_DIR / "alembic" / "versions" / "20260701_0003_lock_down_public_tables.py")
    )

    assert set(migration["APP_MODEL_TABLES"]) == set(Base.metadata.tables)
    assert set(migration["PUBLIC_RLS_TABLES"]) == {
        *Base.metadata.tables,
        "alembic_version",
    }
    assert migration["SUPABASE_PUBLIC_ROLES"] == ("anon", "authenticated")
