"""Add ephemeral source-analysis metadata and comparative versions.

Revision ID: 20260810_0009
Revises: 20260808_0008
Create Date: 2026-08-10
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20260810_0009"
down_revision: str = "20260808_0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_MODEL_TABLES: tuple[str, ...] = ("comparative_source_versions",)
SUPABASE_PUBLIC_ROLES: tuple[str, ...] = ("anon", "authenticated")


def upgrade() -> None:
    op.add_column("engagements", sa.Column("comparative_period_start", sa.Date()))
    op.add_column("engagements", sa.Column("comparative_period_end", sa.Date()))
    with op.batch_alter_table("raw_ingestions") as batch:
        batch.alter_column("file_name", existing_type=sa.String(length=255), nullable=True)
        batch.alter_column("object_key", existing_type=sa.String(length=1024), nullable=True)
        batch.alter_column("sha256_hex", existing_type=sa.String(length=64), nullable=True)
        batch.alter_column("byte_size", existing_type=sa.Integer(), nullable=True)
        batch.add_column(sa.Column("analysis_id", sa.Uuid()))
        batch.add_column(sa.Column("source_purpose", sa.String(length=64)))
        batch.add_column(sa.Column("source_format", sa.String(length=32)))
        batch.add_column(sa.Column("parser_version", sa.String(length=32)))
        batch.add_column(sa.Column("normalized_sha256_hex", sa.String(length=64)))
        batch.add_column(sa.Column("raw_purged_at", sa.DateTime(timezone=True)))
        batch.add_column(sa.Column("confirmed_by", sa.Uuid()))
        batch.add_column(sa.Column("confirmed_at", sa.DateTime(timezone=True)))
        batch.create_unique_constraint("uq_raw_ingestions_analysis_id", ["analysis_id"])
        batch.create_foreign_key(
            "fk_raw_ingestions_confirmed_by_users",
            "users",
            ["confirmed_by"],
            ["user_id"],
        )

    comparative_status = sa.Enum(
        "PREPARER_CONFIRMED",
        "SUBMITTED",
        "REVIEWER_APPROVED",
        "CHANGES_REQUESTED",
        "SUPERSEDED",
        name="comparativeversionstatus",
    )
    op.create_table(
        "comparative_source_versions",
        sa.Column("version_id", sa.Uuid(), primary_key=True),
        sa.Column("analysis_id", sa.Uuid(), nullable=False, unique=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.tenant_id"), nullable=False),
        sa.Column(
            "engagement_id",
            sa.Uuid(),
            sa.ForeignKey("engagements.engagement_id"),
            nullable=False,
        ),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("source_format", sa.String(length=32), nullable=False),
        sa.Column("parser_version", sa.String(length=32), nullable=False),
        sa.Column("normalized_sha256_hex", sa.String(length=64), nullable=False),
        sa.Column("expected_period_start", sa.Date(), nullable=False),
        sa.Column("expected_period_end", sa.Date(), nullable=False),
        sa.Column("selected_period_start", sa.Date(), nullable=False),
        sa.Column("selected_period_end", sa.Date(), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("presentation_unit", sa.String(length=32), nullable=False),
        sa.Column("facts_json", sa.JSON(), nullable=False),
        sa.Column("edits_json", sa.JSON(), nullable=False),
        sa.Column("validations_json", sa.JSON(), nullable=False),
        sa.Column("declaration", sa.Text(), nullable=False),
        sa.Column("status", comparative_status, nullable=False),
        sa.Column("prepared_by", sa.Uuid(), sa.ForeignKey("users.user_id"), nullable=False),
        sa.Column(
            "prepared_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("reviewed_by", sa.Uuid(), sa.ForeignKey("users.user_id")),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("review_comment", sa.Text()),
        sa.Column(
            "supersedes_version_id",
            sa.Uuid(),
            sa.ForeignKey("comparative_source_versions.version_id"),
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "engagement_id",
            "version_number",
            name="uq_comparative_version_number",
        ),
    )
    op.create_index(
        "ix_comparative_source_versions_engagement_id",
        "comparative_source_versions",
        ["engagement_id"],
    )

    if op.get_bind().dialect.name == "postgresql":
        op.execute('ALTER TABLE public."comparative_source_versions" ENABLE ROW LEVEL SECURITY')
        for role in SUPABASE_PUBLIC_ROLES:
            op.execute(
                f"""
                DO $$
                BEGIN
                    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN
                        REVOKE ALL PRIVILEGES ON TABLE
                            public.comparative_source_versions
                        FROM {role};
                    END IF;
                END $$;
                """
            )


def downgrade() -> None:
    op.drop_index(
        "ix_comparative_source_versions_engagement_id",
        table_name="comparative_source_versions",
    )
    op.drop_table("comparative_source_versions")
    with op.batch_alter_table("raw_ingestions") as batch:
        batch.drop_constraint("uq_raw_ingestions_analysis_id", type_="unique")
        batch.drop_constraint("fk_raw_ingestions_confirmed_by_users", type_="foreignkey")
        batch.drop_column("confirmed_at")
        batch.drop_column("confirmed_by")
        batch.drop_column("raw_purged_at")
        batch.drop_column("normalized_sha256_hex")
        batch.drop_column("parser_version")
        batch.drop_column("source_format")
        batch.drop_column("source_purpose")
        batch.drop_column("analysis_id")
        batch.alter_column("byte_size", existing_type=sa.Integer(), nullable=False)
        batch.alter_column("sha256_hex", existing_type=sa.String(length=64), nullable=False)
        batch.alter_column("object_key", existing_type=sa.String(length=1024), nullable=False)
        batch.alter_column("file_name", existing_type=sa.String(length=255), nullable=False)
    op.drop_column("engagements", "comparative_period_end")
    op.drop_column("engagements", "comparative_period_start")
    if op.get_bind().dialect.name == "postgresql":
        sa.Enum(name="comparativeversionstatus").drop(op.get_bind(), checkfirst=True)
