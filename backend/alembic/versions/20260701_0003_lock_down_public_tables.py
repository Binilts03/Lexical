"""Lock down public application tables for Supabase.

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

LOCKED_DOWN_TABLES: tuple[str, ...] = (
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

SUPABASE_PUBLIC_ROLES: tuple[str, ...] = ("anon", "authenticated")


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return

    for table_name in LOCKED_DOWN_TABLES:
        op.execute(f'ALTER TABLE public."{table_name}" ENABLE ROW LEVEL SECURITY')

    for role in SUPABASE_PUBLIC_ROLES:
        op.execute(
            f"""
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN
                    REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM {role};
                    REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public FROM {role};
                    ALTER DEFAULT PRIVILEGES IN SCHEMA public
                        REVOKE ALL PRIVILEGES ON TABLES FROM {role};
                    ALTER DEFAULT PRIVILEGES IN SCHEMA public
                        REVOKE ALL PRIVILEGES ON SEQUENCES FROM {role};
                END IF;
            END $$;
            """
        )


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return

    for table_name in reversed(LOCKED_DOWN_TABLES):
        op.execute(f'ALTER TABLE public."{table_name}" DISABLE ROW LEVEL SECURITY')


def get_revision_identifiers() -> Sequence[str]:
    return (revision,)
