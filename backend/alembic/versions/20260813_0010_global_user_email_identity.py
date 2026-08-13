"""Make user email identity unambiguous across firm accounts.

Revision ID: 20260813_0010
Revises: 20260810_0009
Create Date: 2026-08-13
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20260813_0010"
down_revision: str = "20260810_0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("UPDATE users SET email = lower(trim(email))"))
    duplicate = bind.execute(
        sa.text("SELECT email FROM users GROUP BY email HAVING count(*) > 1 LIMIT 1")
    ).first()
    if duplicate is not None:
        raise RuntimeError(
            "Cannot enforce email-only login: duplicate user emails must be resolved first."
        )
    op.create_index("uq_users_email", "users", ["email"], unique=True)


def downgrade() -> None:
    op.drop_index("uq_users_email", table_name="users")
