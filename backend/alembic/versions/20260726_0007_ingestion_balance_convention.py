"""Add balance convention to raw ingestions.

Revision ID: 20260726_0007
Revises: 20260725_0006
Create Date: 2026-07-26
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20260726_0007"
down_revision: str = "20260725_0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "raw_ingestions",
        sa.Column("balance_convention", sa.String(length=32), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("raw_ingestions", "balance_convention")
