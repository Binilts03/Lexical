"""Remove provisional and projected financial statement modes.

Revision ID: 20260813_0011
Revises: 20260813_0010
Create Date: 2026-08-13
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20260813_0011"
down_revision: str = "20260813_0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    non_actual_ids = "SELECT engagement_id FROM engagements WHERE statement_basis <> 'ACTUAL'"
    quote = bind.dialect.identifier_preparer.quote
    inspector = sa.inspect(bind)
    engagement_tables = {
        table_name
        for table_name in inspector.get_table_names()
        if table_name not in {"alembic_version", "engagements"}
        and "engagement_id" in {column["name"] for column in inspector.get_columns(table_name)}
    }
    dependency_order = [
        table_name
        for table_name, _ in reversed(inspector.get_sorted_table_and_fkc_names())
        if table_name in engagement_tables
    ]
    for table_name in dependency_order:
        bind.execute(
            sa.text(f"DELETE FROM {quote(table_name)} WHERE engagement_id IN ({non_actual_ids})")
        )
    bind.execute(
        sa.text(
            "UPDATE engagements SET prior_engagement_id = NULL "
            f"WHERE prior_engagement_id IN ({non_actual_ids})"
        )
    )
    bind.execute(sa.text(f"DELETE FROM engagements WHERE engagement_id IN ({non_actual_ids})"))

    state_rows = bind.execute(
        sa.text("SELECT engagement_id, notes_json FROM engagement_state_records")
    ).mappings()
    for row in state_rows:
        notes = row["notes_json"]
        if isinstance(notes, str):
            notes = json.loads(notes)
        notes = dict(notes or {})
        basis_details = notes.pop("basis_details", None)
        if isinstance(basis_details, dict) and isinstance(basis_details.get("actual"), dict):
            actual = basis_details["actual"]
            notes["source_confirmation"] = {
                "balances_finalised": bool(actual.get("balances_finalised", False)),
                "reconciliation_reference": str(
                    actual.get("reconciliation_reference", "") or ""
                ).strip(),
            }
        update_state = sa.text(
            "UPDATE engagement_state_records SET notes_json = :notes_json "
            "WHERE engagement_id = :engagement_id"
        ).bindparams(sa.bindparam("notes_json", type_=sa.JSON()))
        bind.execute(
            update_state,
            {
                "engagement_id": row["engagement_id"],
                "notes_json": notes,
            },
        )

    with op.batch_alter_table("engagements") as batch:
        batch.drop_constraint("uq_engagements_tenant_entity_period_basis", type_="unique")
        batch.create_unique_constraint(
            "uq_engagements_tenant_entity_period",
            ["tenant_id", "entity_id", "period_start", "period_end"],
        )
        batch.drop_column("statement_basis")
    if bind.dialect.name == "postgresql":
        sa.Enum(name="statementbasis").drop(bind, checkfirst=True)


def downgrade() -> None:
    raise RuntimeError("The removed financial-statement modes cannot be restored by downgrade.")
