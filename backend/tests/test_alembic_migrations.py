import runpy
from json import dumps, loads
from pathlib import Path
from uuid import uuid4

from alembic.config import Config
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine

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
    assert "statement_basis" not in {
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


def test_actual_only_migration_deletes_non_actual_engagements(tmp_path: Path) -> None:
    database_path = tmp_path / "migration-non-actual.db"
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")
    command.upgrade(config, "20260813_0010")

    engine = create_engine(f"sqlite:///{database_path}")
    engagement_id = _seed_legacy_engagement(engine, basis="PROJECTED")

    command.upgrade(config, "head")
    with engine.connect() as connection:
        assert (
            connection.execute(
                text("SELECT count(*) FROM engagements WHERE engagement_id = :id"),
                {"id": engagement_id},
            ).scalar_one()
            == 0
        )


def test_actual_only_migration_deletes_dependent_data_with_foreign_keys_enabled(
    tmp_path: Path,
) -> None:
    database_path = tmp_path / "migration-non-actual-dependent.db"
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")

    event.listen(Engine, "connect", _enable_sqlite_foreign_keys)
    try:
        command.upgrade(config, "20260813_0010")
        engine = create_engine(f"sqlite:///{database_path}")
        engagement_id = _seed_legacy_engagement(
            engine,
            basis="PROVISIONAL",
            with_dependent_data=True,
        )

        command.upgrade(config, "head")
        with engine.connect() as connection:
            assert connection.execute(text("PRAGMA foreign_key_check")).all() == []
            for table_name in (
                "ledger_classifications",
                "normalized_ledgers",
                "raw_ingestions",
                "engagements",
            ):
                assert (
                    connection.execute(
                        text(f"SELECT count(*) FROM {table_name} WHERE engagement_id = :id"),
                        {"id": engagement_id},
                    ).scalar_one()
                    == 0
                )
    finally:
        event.remove(Engine, "connect", _enable_sqlite_foreign_keys)


def test_actual_only_migration_preserves_finalisation_evidence(tmp_path: Path) -> None:
    database_path = tmp_path / "migration-finalisation.db"
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{database_path}")
    command.upgrade(config, "20260813_0010")

    engine = create_engine(f"sqlite:///{database_path}")
    engagement_id = _seed_legacy_engagement(
        engine,
        basis="ACTUAL",
        notes={
            "basis_details": {
                "actual": {
                    "balances_finalised": True,
                    "reconciliation_reference": "WP-01",
                }
            }
        },
    )

    command.upgrade(config, "head")
    with engine.connect() as connection:
        notes = connection.execute(
            text("SELECT notes_json FROM engagement_state_records WHERE engagement_id = :id"),
            {"id": engagement_id},
        ).scalar_one()
    payload = loads(notes) if isinstance(notes, str) else notes
    assert payload["source_confirmation"] == {
        "balances_finalised": True,
        "reconciliation_reference": "WP-01",
    }
    assert "basis_details" not in payload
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


def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def _seed_legacy_engagement(
    engine,
    *,
    basis: str,
    notes: dict | None = None,
    with_dependent_data: bool = False,
) -> str:
    tenant_id, user_id, entity_id, engagement_id = (uuid4().hex for _ in range(4))
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO tenants (tenant_id, firm_name, subscription_status) "
                "VALUES (:id, 'Firm', 'TRIAL')"
            ),
            {"id": tenant_id},
        )
        connection.execute(
            text(
                "INSERT INTO users "
                "(user_id, tenant_id, email, name, role, is_active) "
                "VALUES (:id, :tenant, 'owner@example.test', 'Owner', 'firm_admin', 1)"
            ),
            {"id": user_id, "tenant": tenant_id},
        )
        connection.execute(
            text(
                "INSERT INTO client_entities "
                "(entity_id, tenant_id, name, constitution, is_active) "
                "VALUES (:id, :tenant, 'Client', 'LLP', 1)"
            ),
            {"id": entity_id, "tenant": tenant_id},
        )
        connection.execute(
            text(
                "INSERT INTO engagements "
                "(engagement_id, tenant_id, entity_id, period_start, period_end, status, "
                "created_by, is_active, statement_basis) "
                "VALUES (:id, :tenant, :entity, '2025-04-01', '2026-03-31', "
                "'DRAFT', :user, 1, :basis)"
            ),
            {
                "basis": basis,
                "entity": entity_id,
                "id": engagement_id,
                "tenant": tenant_id,
                "user": user_id,
            },
        )
        if notes is not None:
            connection.execute(
                text(
                    "INSERT INTO engagement_state_records "
                    "(engagement_id, tenant_id, comparative_source, rounding_basis, "
                    "is_first_year, is_msme, as18_as28_exempt, "
                    "as22_deferred_tax_exemption_availed, cash_flow_included, notes_json) "
                    "VALUES (:id, :tenant, 'NONE', 'FULL_RUPEES', 0, 0, 0, 0, 0, :notes)"
                ),
                {"id": engagement_id, "notes": dumps(notes), "tenant": tenant_id},
            )
        if with_dependent_data:
            ingestion_id, ledger_id, classification_id = (uuid4().hex for _ in range(3))
            connection.execute(
                text(
                    "INSERT INTO raw_ingestions "
                    "(ingestion_id, tenant_id, engagement_id, source_channel, status, "
                    "imported_by) VALUES (:id, :tenant, :engagement, 'TALLY_XML', "
                    "'VALIDATED', :user)"
                ),
                {
                    "engagement": engagement_id,
                    "id": ingestion_id,
                    "tenant": tenant_id,
                    "user": user_id,
                },
            )
            connection.execute(
                text(
                    "INSERT INTO normalized_ledgers "
                    "(ledger_id, ingestion_id, tenant_id, engagement_id, ledger_name, "
                    "closing_balance) VALUES (:id, :ingestion, :tenant, :engagement, "
                    "'Cash', 100)"
                ),
                {
                    "engagement": engagement_id,
                    "id": ledger_id,
                    "ingestion": ingestion_id,
                    "tenant": tenant_id,
                },
            )
            connection.execute(
                text(
                    "INSERT INTO ledger_classifications "
                    "(classification_id, ledger_id, tenant_id, engagement_id, "
                    "ledger_name, icai_note, confidence, classification_source, "
                    "confirmed, requires_review, reason, closing_balance, balance_nature) "
                    "VALUES (:id, :ledger, :tenant, :engagement, 'Cash', 'NOTE_13', "
                    "'HIGH', 'TALLY_GROUP', 1, 0, 'Mapped', 100, 'DEBIT')"
                ),
                {
                    "engagement": engagement_id,
                    "id": classification_id,
                    "ledger": ledger_id,
                    "tenant": tenant_id,
                },
            )
    return engagement_id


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
