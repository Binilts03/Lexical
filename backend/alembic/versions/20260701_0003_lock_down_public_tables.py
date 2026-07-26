"""Lock down public application tables for Supabase.

NOTE: this migration is a Supabase PostgREST lockdown, not tenant isolation.
Enabling RLS without policies and revoking the anon/authenticated roles keeps
the public Supabase API surface away from application tables; tenant isolation
itself is enforced at the application layer (tenant_id predicates plus the
auth guards), and the app intentionally connects as the table-owning role,
which bypasses RLS. See "Tenancy isolation decision" in docs/ARCHITECTURE.md.

Revision ID: 20260701_0003
Revises: 20260619_0002
Create Date: 2026-07-01
"""

from collections.abc import Sequence

from alembic import op

revision = "20260701_0003"
down_revision = "20260619_0002"
branch_labels = None
depends_on = None

APP_MODEL_TABLES: tuple[str, ...] = (
    "bill_outstanding_records",
    "client_entities",
    "engagement_compliance_profiles",
    "engagement_state_records",
    "engagement_workflow_events",
    "engagements",
    "generated_exports",
    "import_issue_records",
    "ingestion_processing_jobs",
    "ledger_classifications",
    "normalized_ledgers",
    "raw_ingestion_source_files",
    "raw_ingestions",
    "refresh_token_sessions",
    "stock_summary_records",
    "tenants",
    "users",
    "zoho_asset_reference_records",
    "zoho_oauth_states",
)
PUBLIC_RLS_TABLES: tuple[str, ...] = (*APP_MODEL_TABLES, "alembic_version")
LOCKED_DOWN_TABLES = PUBLIC_RLS_TABLES

SUPABASE_PUBLIC_ROLES: tuple[str, ...] = ("anon", "authenticated")


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return

    for table_name in PUBLIC_RLS_TABLES:
        op.execute(f"ALTER TABLE public.{_quote_identifier(table_name)} ENABLE ROW LEVEL SECURITY")

    for role in SUPABASE_PUBLIC_ROLES:
        role_name = _quote_identifier(role)
        role_literal = _sql_literal(role)
        op.execute(
            f"""
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = {role_literal}) THEN
                    REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM {role_name};
                    REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public FROM {role_name};
                    ALTER DEFAULT PRIVILEGES IN SCHEMA public
                        REVOKE ALL PRIVILEGES ON TABLES FROM {role_name};
                    ALTER DEFAULT PRIVILEGES IN SCHEMA public
                        REVOKE ALL PRIVILEGES ON SEQUENCES FROM {role_name};
                END IF;
            END $$;
            """
        )


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return

    for table_name in reversed(PUBLIC_RLS_TABLES):
        op.execute(f"ALTER TABLE public.{_quote_identifier(table_name)} DISABLE ROW LEVEL SECURITY")


def get_revision_identifiers() -> Sequence[str]:
    return (revision,)


def _quote_identifier(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def _sql_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"
