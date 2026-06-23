"""foundation lineage tables

Revision ID: 20260604_0001
Revises:
Create Date: 2026-06-04
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20260604_0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tenants",
        sa.Column("tenant_id", sa.Uuid(), primary_key=True),
        sa.Column("firm_name", sa.String(length=255), nullable=False),
        sa.Column("subscription_status", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "users",
        sa.Column("user_id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.tenant_id"), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("role", sa.Enum("firm_admin", "processor", "reviewer", name="userrole")),
        sa.Column("password_hash", sa.String(length=255)),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("tenant_id", "email", name="uq_users_tenant_email"),
    )
    op.create_table(
        "client_entities",
        sa.Column("entity_id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.tenant_id"), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("constitution", sa.String(length=64), nullable=False),
        sa.Column("nature_of_business", sa.Text()),
        sa.Column("pan", sa.String(length=10)),
        sa.Column("address", sa.Text()),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "engagements",
        sa.Column("engagement_id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.tenant_id"), nullable=False),
        sa.Column(
            "entity_id",
            sa.Uuid(),
            sa.ForeignKey("client_entities.entity_id"),
            nullable=False,
        ),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column(
            "status",
            sa.Enum("DRAFT", "IN_REVIEW", "APPROVED", "EXPORTED", name="engagementstatus"),
            nullable=False,
        ),
        sa.Column("prior_engagement_id", sa.Uuid(), sa.ForeignKey("engagements.engagement_id")),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.user_id"), nullable=False),
        sa.Column("assigned_processor_id", sa.Uuid(), sa.ForeignKey("users.user_id")),
        sa.Column("assigned_reviewer_id", sa.Uuid(), sa.ForeignKey("users.user_id")),
        sa.Column("approved_by", sa.Uuid(), sa.ForeignKey("users.user_id")),
        sa.Column("approved_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint(
            "tenant_id",
            "entity_id",
            "period_start",
            "period_end",
            name="uq_engagements_tenant_entity_period",
        ),
    )
    op.create_table(
        "engagement_workflow_events",
        sa.Column("event_id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.tenant_id"), nullable=False),
        sa.Column(
            "engagement_id",
            sa.Uuid(),
            sa.ForeignKey("engagements.engagement_id"),
            nullable=False,
        ),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.user_id"), nullable=False),
        sa.Column("processor_id", sa.Uuid(), sa.ForeignKey("users.user_id")),
        sa.Column("reviewer_id", sa.Uuid(), sa.ForeignKey("users.user_id")),
        sa.Column("comment", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "engagement_state_records",
        sa.Column(
            "engagement_id",
            sa.Uuid(),
            sa.ForeignKey("engagements.engagement_id"),
            primary_key=True,
        ),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.tenant_id"), nullable=False),
        sa.Column("comparative_source", sa.String(length=64), nullable=False),
        sa.Column("rounding_basis", sa.String(length=32), nullable=False),
        sa.Column("is_first_year", sa.Boolean(), nullable=False),
        sa.Column("is_msme", sa.Boolean(), nullable=False),
        sa.Column("as18_as28_exempt", sa.Boolean(), nullable=False),
        sa.Column("as22_deferred_tax_exemption_availed", sa.Boolean(), nullable=False),
        sa.Column("cash_flow_included", sa.Boolean(), nullable=False),
        sa.Column("notes_json", sa.JSON(), nullable=False),
        sa.Column("updated_by", sa.Uuid(), sa.ForeignKey("users.user_id")),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "raw_ingestions",
        sa.Column("ingestion_id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.tenant_id"), nullable=False),
        sa.Column(
            "engagement_id",
            sa.Uuid(),
            sa.ForeignKey("engagements.engagement_id"),
            nullable=False,
        ),
        sa.Column(
            "source_channel",
            sa.Enum(
                "TALLY_XML",
                "TALLY_NCE_XML",
                "ZOHO_API",
                "EXCEL",
                "CSV",
                name="sourcechannel",
            ),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum(
                "RECEIVED",
                "PROCESSING",
                "VALIDATED",
                "REJECTED",
                "FAILED",
                name="ingestionstatus",
            ),
            nullable=False,
        ),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("object_key", sa.String(length=1024), nullable=False),
        sa.Column("sha256_hex", sa.String(length=64), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("imported_by", sa.Uuid(), sa.ForeignKey("users.user_id"), nullable=False),
        sa.Column("imported_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "zoho_oauth_states",
        sa.Column("state_hash", sa.String(length=64), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.tenant_id"), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.user_id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "raw_ingestion_source_files",
        sa.Column("source_file_id", sa.Uuid(), primary_key=True),
        sa.Column(
            "ingestion_id",
            sa.Uuid(),
            sa.ForeignKey("raw_ingestions.ingestion_id"),
            nullable=False,
        ),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.tenant_id"), nullable=False),
        sa.Column(
            "engagement_id",
            sa.Uuid(),
            sa.ForeignKey("engagements.engagement_id"),
            nullable=False,
        ),
        sa.Column("file_role", sa.String(length=64), nullable=False),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("object_key", sa.String(length=1024), nullable=False),
        sa.Column("sha256_hex", sa.String(length=64), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("is_primary", sa.Boolean(), nullable=False),
        sa.Column("imported_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "normalized_ledgers",
        sa.Column("ledger_id", sa.Uuid(), primary_key=True),
        sa.Column(
            "ingestion_id",
            sa.Uuid(),
            sa.ForeignKey("raw_ingestions.ingestion_id"),
            nullable=False,
        ),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.tenant_id"), nullable=False),
        sa.Column(
            "engagement_id",
            sa.Uuid(),
            sa.ForeignKey("engagements.engagement_id"),
            nullable=False,
        ),
        sa.Column("ledger_name", sa.String(length=512), nullable=False),
        sa.Column("source_parent_group", sa.String(length=255)),
        sa.Column("source_account_type", sa.String(length=255)),
        sa.Column("opening_balance", sa.Numeric(20, 2)),
        sa.Column("closing_balance", sa.Numeric(20, 2), nullable=False),
    )
    op.create_table(
        "bill_outstanding_records",
        sa.Column("bill_id", sa.Uuid(), primary_key=True),
        sa.Column(
            "ingestion_id",
            sa.Uuid(),
            sa.ForeignKey("raw_ingestions.ingestion_id"),
            nullable=False,
        ),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.tenant_id"), nullable=False),
        sa.Column(
            "engagement_id",
            sa.Uuid(),
            sa.ForeignKey("engagements.engagement_id"),
            nullable=False,
        ),
        sa.Column("direction", sa.String(length=16), nullable=False),
        sa.Column("party_name", sa.String(length=512), nullable=False),
        sa.Column("bill_number", sa.String(length=255)),
        sa.Column("bill_date", sa.Date()),
        sa.Column("due_date", sa.Date()),
        sa.Column("outstanding_amount", sa.Numeric(20, 2), nullable=False),
        sa.Column("source_channel", sa.String(length=32), nullable=False),
        sa.Column("ageing_days", sa.Integer(), nullable=False),
        sa.Column("ageing_bucket", sa.String(length=64), nullable=False),
        sa.Column("is_msme", sa.Boolean(), nullable=False),
        sa.Column("is_secured", sa.Boolean(), nullable=False),
        sa.Column("is_doubtful", sa.Boolean(), nullable=False),
    )
    op.create_table(
        "stock_summary_records",
        sa.Column("stock_id", sa.Uuid(), primary_key=True),
        sa.Column(
            "ingestion_id",
            sa.Uuid(),
            sa.ForeignKey("raw_ingestions.ingestion_id"),
            nullable=False,
        ),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.tenant_id"), nullable=False),
        sa.Column(
            "engagement_id",
            sa.Uuid(),
            sa.ForeignKey("engagements.engagement_id"),
            nullable=False,
        ),
        sa.Column("item_name", sa.String(length=512), nullable=False),
        sa.Column("stock_group", sa.String(length=255)),
        sa.Column("unit", sa.String(length=64)),
        sa.Column("opening_qty", sa.Numeric(20, 2)),
        sa.Column("opening_value", sa.Numeric(20, 2)),
        sa.Column("closing_qty", sa.Numeric(20, 2)),
        sa.Column("closing_value", sa.Numeric(20, 2)),
    )
    op.create_table(
        "zoho_asset_reference_records",
        sa.Column("asset_reference_id", sa.Uuid(), primary_key=True),
        sa.Column(
            "ingestion_id",
            sa.Uuid(),
            sa.ForeignKey("raw_ingestions.ingestion_id"),
            nullable=False,
        ),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.tenant_id"), nullable=False),
        sa.Column(
            "engagement_id",
            sa.Uuid(),
            sa.ForeignKey("engagements.engagement_id"),
            nullable=False,
        ),
        sa.Column("asset_name", sa.String(length=512), nullable=False),
        sa.Column("asset_number", sa.String(length=255)),
        sa.Column("purchase_price", sa.Numeric(20, 2)),
        sa.Column("current_value", sa.Numeric(20, 2)),
        sa.Column("purchase_date", sa.Date()),
        sa.Column("depreciation_type", sa.String(length=128)),
        sa.Column("asset_account_id", sa.String(length=255)),
    )
    op.create_table(
        "ingestion_processing_jobs",
        sa.Column("job_id", sa.Uuid(), primary_key=True),
        sa.Column(
            "ingestion_id",
            sa.Uuid(),
            sa.ForeignKey("raw_ingestions.ingestion_id"),
            nullable=False,
        ),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.tenant_id"), nullable=False),
        sa.Column(
            "engagement_id",
            sa.Uuid(),
            sa.ForeignKey("engagements.engagement_id"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum(
                "QUEUED",
                "RUNNING",
                "SUCCEEDED",
                "FAILED",
                name="ingestionprocessingjobstatus",
            ),
            nullable=False,
        ),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("last_error", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "ledger_classifications",
        sa.Column("classification_id", sa.Uuid(), primary_key=True),
        sa.Column(
            "ledger_id",
            sa.Uuid(),
            sa.ForeignKey("normalized_ledgers.ledger_id"),
            nullable=False,
        ),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.tenant_id"), nullable=False),
        sa.Column(
            "engagement_id",
            sa.Uuid(),
            sa.ForeignKey("engagements.engagement_id"),
            nullable=False,
        ),
        sa.Column("ledger_name", sa.String(length=512), nullable=False),
        sa.Column("icai_note", sa.String(length=128), nullable=False),
        sa.Column("icai_subclassification", sa.String(length=128)),
        sa.Column(
            "confidence",
            sa.Enum("HIGH", "MEDIUM", "LOW", name="classificationconfidence"),
            nullable=False,
        ),
        sa.Column(
            "classification_source",
            sa.Enum(
                "PRIOR_YEAR",
                "TALLY_GROUP",
                "ZOHO_ACCOUNT_TYPE",
                "KEYWORD",
                "USER_MANUAL",
                "UNCLASSIFIED",
                name="classificationsource",
            ),
            nullable=False,
        ),
        sa.Column("confirmed", sa.Boolean(), nullable=False),
        sa.Column("requires_review", sa.Boolean(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("closing_balance", sa.Numeric(20, 2), nullable=False),
        sa.Column("balance_nature", sa.String(length=16), nullable=False),
        sa.Column("override_reason", sa.Text()),
        sa.Column("reviewed_by", sa.Uuid(), sa.ForeignKey("users.user_id")),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("tenant_id", "engagement_id", "ledger_id"),
    )
    op.create_table(
        "import_issue_records",
        sa.Column("issue_id", sa.Uuid(), primary_key=True),
        sa.Column(
            "ingestion_id",
            sa.Uuid(),
            sa.ForeignKey("raw_ingestions.ingestion_id"),
            nullable=False,
        ),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.tenant_id"), nullable=False),
        sa.Column(
            "engagement_id",
            sa.Uuid(),
            sa.ForeignKey("engagements.engagement_id"),
            nullable=False,
        ),
        sa.Column("code", sa.String(length=128), nullable=False),
        sa.Column("severity", sa.String(length=32), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("difference", sa.Numeric(20, 2)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "generated_exports",
        sa.Column("export_id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.tenant_id"), nullable=False),
        sa.Column(
            "engagement_id",
            sa.Uuid(),
            sa.ForeignKey("engagements.engagement_id"),
            nullable=False,
        ),
        sa.Column("export_format", sa.Enum("XLSX", "PDF", name="exportformat"), nullable=False),
        sa.Column("mode", sa.Enum("DRAFT", "FINAL", name="exportmode"), nullable=False),
        sa.Column(
            "status",
            sa.Enum("GENERATED", "BLOCKED", name="exportstatus"),
            nullable=False,
        ),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("object_key", sa.String(length=1024), nullable=False),
        sa.Column("sha256_hex", sa.String(length=64), nullable=False),
        sa.Column("canonical_state_sha256", sa.String(length=64), nullable=False),
        sa.Column("source_package_sha256", sa.String(length=64), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("validation_summary", sa.Text(), nullable=False),
        sa.Column("generated_by", sa.Uuid(), sa.ForeignKey("users.user_id"), nullable=False),
        sa.Column("generated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        "engagement_compliance_profiles",
        sa.Column(
            "engagement_id",
            sa.Uuid(),
            sa.ForeignKey("engagements.engagement_id"),
            primary_key=True,
        ),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.tenant_id"), nullable=False),
        sa.Column("entity_signatory_name", sa.String(length=255)),
        sa.Column("entity_signatory_designation", sa.String(length=128)),
        sa.Column("entity_signing_place", sa.String(length=128)),
        sa.Column("entity_signing_date", sa.Date()),
        sa.Column("ca_name", sa.String(length=255)),
        sa.Column("ca_membership_number", sa.String(length=6)),
        sa.Column("firm_registration_number", sa.String(length=32)),
        sa.Column("ca_signing_place", sa.String(length=128)),
        sa.Column("ca_signing_date", sa.Date()),
        sa.Column("udin", sa.String(length=32)),
        sa.Column("msme_no_amounts_due", sa.Boolean(), nullable=False),
        sa.Column("msme_principal_outstanding", sa.Numeric(20, 2), nullable=False),
        sa.Column("msme_interest_outstanding", sa.Numeric(20, 2), nullable=False),
        sa.Column("updated_by", sa.Uuid(), sa.ForeignKey("users.user_id"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("engagement_compliance_profiles")
    op.drop_table("generated_exports")
    op.drop_table("import_issue_records")
    op.drop_table("ledger_classifications")
    op.drop_table("ingestion_processing_jobs")
    op.drop_table("zoho_asset_reference_records")
    op.drop_table("stock_summary_records")
    op.drop_table("bill_outstanding_records")
    op.drop_table("normalized_ledgers")
    op.drop_table("raw_ingestion_source_files")
    op.drop_table("zoho_oauth_states")
    op.drop_table("raw_ingestions")
    op.drop_table("engagement_state_records")
    op.drop_table("engagement_workflow_events")
    op.drop_table("engagements")
    op.drop_table("client_entities")
    op.drop_table("users")
    op.drop_table("tenants")
