"""Add Razorpay billing orders and subscription expiry.

Revision ID: 20260713_0005
Revises: 20260713_0004
Create Date: 2026-07-13
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20260713_0005"
down_revision: str = "20260713_0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_MODEL_TABLES: tuple[str, ...] = ("billing_orders", "razorpay_webhook_events")
SUPABASE_PUBLIC_ROLES: tuple[str, ...] = ("anon", "authenticated")


def upgrade() -> None:
    plan = sa.Enum("MONTHLY", "ANNUAL", name="billingplan")
    status = sa.Enum("CREATED", "VERIFIED", "PAID", "FAILED", name="billingorderstatus")
    op.add_column("tenants", sa.Column("subscription_ends_at", sa.DateTime(timezone=True)))
    op.create_table(
        "billing_orders",
        sa.Column("billing_order_id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.tenant_id"), nullable=False),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.user_id"), nullable=False),
        sa.Column("plan", plan, nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("receipt", sa.String(length=40), nullable=False, unique=True),
        sa.Column("razorpay_order_id", sa.String(length=64), nullable=False, unique=True),
        sa.Column("razorpay_payment_id", sa.String(length=64), unique=True),
        sa.Column("status", status, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("paid_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "razorpay_webhook_events",
        sa.Column("event_id", sa.String(length=128), primary_key=True),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    if op.get_bind().dialect.name == "postgresql":
        for table_name in APP_MODEL_TABLES:
            op.execute(f'ALTER TABLE public."{table_name}" ENABLE ROW LEVEL SECURITY')
        for role in SUPABASE_PUBLIC_ROLES:
            op.execute(
                f"""
                DO $$
                BEGIN
                    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN
                        REVOKE ALL PRIVILEGES ON TABLE
                            public.billing_orders,
                            public.razorpay_webhook_events
                        FROM {role};
                    END IF;
                END $$;
                """
            )


def downgrade() -> None:
    op.drop_table("razorpay_webhook_events")
    op.drop_table("billing_orders")
    op.drop_column("tenants", "subscription_ends_at")
    if op.get_bind().dialect.name == "postgresql":
        sa.Enum(name="billingorderstatus").drop(op.get_bind(), checkfirst=True)
        sa.Enum(name="billingplan").drop(op.get_bind(), checkfirst=True)
