"""Add actual, provisional, and projected statement bases.

Revision ID: 20260713_0004
Revises: 20260701_0003
Create Date: 2026-07-13
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20260713_0004"
down_revision: str = "20260701_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    basis = sa.Enum("ACTUAL", "PROVISIONAL", "PROJECTED", name="statementbasis")
    if op.get_bind().dialect.name == "postgresql":
        basis.create(op.get_bind(), checkfirst=True)
    with op.batch_alter_table("engagements") as batch:
        batch.add_column(
            sa.Column(
                "statement_basis",
                basis,
                nullable=False,
                server_default="ACTUAL",
            )
        )
        batch.drop_constraint("uq_engagements_tenant_entity_period", type_="unique")
        batch.create_unique_constraint(
            "uq_engagements_tenant_entity_period_basis",
            ["tenant_id", "entity_id", "period_start", "period_end", "statement_basis"],
        )


def downgrade() -> None:
    with op.batch_alter_table("engagements") as batch:
        batch.drop_constraint("uq_engagements_tenant_entity_period_basis", type_="unique")
        batch.create_unique_constraint(
            "uq_engagements_tenant_entity_period",
            ["tenant_id", "entity_id", "period_start", "period_end"],
        )
        batch.drop_column("statement_basis")
    if op.get_bind().dialect.name == "postgresql":
        sa.Enum(name="statementbasis").drop(op.get_bind(), checkfirst=True)
