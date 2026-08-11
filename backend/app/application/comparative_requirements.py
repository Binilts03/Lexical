from __future__ import annotations

from uuid import UUID

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.domain.note_schedules import note_number_from_code
from app.persistence.models import LedgerClassification, NormalizedLedger


def applicable_comparative_targets(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
) -> set[str]:
    rows = session.execute(
        select(LedgerClassification.icai_note, NormalizedLedger.closing_balance)
        .join(
            NormalizedLedger,
            and_(
                NormalizedLedger.ledger_id == LedgerClassification.ledger_id,
                NormalizedLedger.tenant_id == LedgerClassification.tenant_id,
                NormalizedLedger.engagement_id == LedgerClassification.engagement_id,
            ),
        )
        .where(
            LedgerClassification.tenant_id == tenant_id,
            LedgerClassification.engagement_id == engagement_id,
            NormalizedLedger.tenant_id == tenant_id,
            NormalizedLedger.engagement_id == engagement_id,
            NormalizedLedger.closing_balance != 0,
        )
    )
    note_numbers = {
        note_number
        for icai_note, _closing_balance in rows
        if (note_number := note_number_from_code(icai_note)) is not None and 3 <= note_number <= 26
    }
    return {f"NOTE_{note_number}_TOTAL" for note_number in note_numbers}
