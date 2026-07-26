"""Harden users.role, add hot-path indexes, and dedupe active ingestion jobs.

Revision ID: 20260725_0006
Revises: 20260713_0005
Create Date: 2026-07-25
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20260725_0006"
down_revision: str = "20260713_0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# engagement_state_records is intentionally absent: its engagement_id is the
# primary key, so the PK already backs engagement lookups.
ENGAGEMENT_ID_INDEXES: tuple[tuple[str, str], ...] = (
    ("ix_raw_ingestions_engagement_id", "raw_ingestions"),
    ("ix_normalized_ledgers_engagement_id", "normalized_ledgers"),
    ("ix_ledger_classifications_engagement_id", "ledger_classifications"),
    ("ix_bill_outstanding_records_engagement_id", "bill_outstanding_records"),
    ("ix_generated_exports_engagement_id", "generated_exports"),
    ("ix_engagement_workflow_events_engagement_id", "engagement_workflow_events"),
)
TENANT_ID_INDEXES: tuple[tuple[str, str], ...] = (
    ("ix_engagements_tenant_id", "engagements"),
    ("ix_billing_orders_tenant_id", "billing_orders"),
)
ACTIVE_JOB_INDEX = "uq_ingestion_processing_jobs_active_ingestion_id"


def upgrade() -> None:
    for index_name, table_name in ENGAGEMENT_ID_INDEXES:
        op.create_index(index_name, table_name, ["engagement_id"])
    for index_name, table_name in TENANT_ID_INDEXES:
        op.create_index(index_name, table_name, ["tenant_id"])

    if op.get_bind().dialect.name != "postgresql":
        return

    op.execute("UPDATE users SET role = 'processor' WHERE role IS NULL")
    op.alter_column("users", "role", nullable=False)
    op.create_index(
        ACTIVE_JOB_INDEX,
        "ingestion_processing_jobs",
        ["ingestion_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('QUEUED', 'RUNNING')"),
    )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.drop_index(ACTIVE_JOB_INDEX, table_name="ingestion_processing_jobs")
        op.alter_column("users", "role", nullable=True)
    for index_name, table_name in reversed(TENANT_ID_INDEXES):
        op.drop_index(index_name, table_name=table_name)
    for index_name, table_name in reversed(ENGAGEMENT_ID_INDEXES):
        op.drop_index(index_name, table_name=table_name)
