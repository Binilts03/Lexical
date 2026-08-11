from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.application.engagement_state import invalidate_note_review_approvals
from app.domain.exceptions import EntityNotFoundError
from app.domain.imports.models import ImportResult
from app.domain.note_schedules import note_number_from_code
from app.persistence.models import (
    BillOutstandingRecord,
    ClassificationSource,
    Engagement,
    EngagementStateRecord,
    EngagementStatus,
    EngagementWorkflowEvent,
    LedgerClassification,
    NormalizedLedger,
    RawIngestion,
    StockSummaryRecord,
    ZohoAssetReferenceRecord,
)

_CENT = Decimal("0.01")

_PRESERVED_CLASSIFICATION_SOURCES = {
    ClassificationSource.USER_MANUAL,
    ClassificationSource.PRIOR_YEAR,
}


def persist_normalized_ledgers(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
    ingestion_id: UUID,
    result: ImportResult,
) -> list[NormalizedLedger]:
    ingestion = session.scalar(
        select(RawIngestion).where(
            RawIngestion.ingestion_id == ingestion_id,
            RawIngestion.tenant_id == tenant_id,
            RawIngestion.engagement_id == engagement_id,
        )
    )
    if ingestion is None:
        raise EntityNotFoundError("Raw ingestion does not belong to tenant and engagement.")

    preserved_classifications = _replace_existing_current_source_state(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        actor_id=ingestion.imported_by,
    )
    rows = [
        NormalizedLedger(
            ingestion_id=ingestion_id,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            ledger_name=ledger.ledger_name,
            source_parent_group=ledger.source_parent_group,
            source_account_type=ledger.source_account_type,
            opening_balance=_optional_money(ledger.opening_balance),
            closing_balance=_money(ledger.closing_balance),
        )
        for ledger in result.ledgers
    ]
    session.add_all(
        [
            *rows,
            *[
                BillOutstandingRecord(
                    ingestion_id=ingestion_id,
                    tenant_id=tenant_id,
                    engagement_id=engagement_id,
                    direction="RECEIVABLE",
                    party_name=bill.party_name,
                    bill_number=bill.bill_number,
                    bill_date=bill.bill_date,
                    due_date=bill.due_date,
                    outstanding_amount=_money(bill.outstanding_amount),
                    source_channel=bill.source_channel.value,
                    ageing_days=bill.ageing_days,
                    ageing_bucket=bill.ageing_bucket.value,
                    is_msme=bill.is_msme,
                )
                for bill in result.trade_receivables
            ],
            *[
                BillOutstandingRecord(
                    ingestion_id=ingestion_id,
                    tenant_id=tenant_id,
                    engagement_id=engagement_id,
                    direction="PAYABLE",
                    party_name=bill.party_name,
                    bill_number=bill.bill_number,
                    bill_date=bill.bill_date,
                    due_date=bill.due_date,
                    outstanding_amount=_money(bill.outstanding_amount),
                    source_channel=bill.source_channel.value,
                    ageing_days=bill.ageing_days,
                    ageing_bucket=bill.ageing_bucket.value,
                    is_msme=bill.is_msme,
                )
                for bill in result.trade_payables
            ],
            *[
                StockSummaryRecord(
                    ingestion_id=ingestion_id,
                    tenant_id=tenant_id,
                    engagement_id=engagement_id,
                    item_name=row.item_name,
                    stock_group=row.stock_group,
                    unit=None,
                    opening_qty=_optional_money(row.opening_qty),
                    opening_value=_optional_money(row.opening_value),
                    closing_qty=_optional_money(row.closing_qty),
                    closing_value=_optional_money(row.closing_value),
                )
                for row in result.stock_summary
            ],
            *[
                ZohoAssetReferenceRecord(
                    ingestion_id=ingestion_id,
                    tenant_id=tenant_id,
                    engagement_id=engagement_id,
                    asset_name=asset.asset_name,
                    asset_number=asset.asset_number,
                    purchase_price=_optional_money(asset.purchase_price),
                    current_value=_optional_money(asset.current_value),
                    purchase_date=asset.purchase_date,
                    depreciation_type=asset.depreciation_type,
                    asset_account_id=asset.asset_account_id,
                )
                for asset in result.asset_references
            ],
        ]
    )
    session.flush()
    _restore_preserved_classifications(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ledgers=rows,
        snapshots=preserved_classifications,
    )
    return rows


def _replace_existing_current_source_state(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
    actor_id: UUID,
) -> list[dict[str, object]]:
    affected_notes = set(range(3, 27))
    existing_classifications = list(
        session.scalars(
            select(LedgerClassification).where(
                LedgerClassification.tenant_id == tenant_id,
                LedgerClassification.engagement_id == engagement_id,
            )
        )
    )
    affected_notes.update(
        note_number
        for note_number in (
            note_number_from_code(classification.icai_note)
            for classification in existing_classifications
        )
        if note_number is not None and 1 <= note_number <= 30
    )
    preserved_snapshots = [
        {
            "ledger_name": classification.ledger_name,
            "icai_note": classification.icai_note,
            "icai_subclassification": classification.icai_subclassification,
            "confidence": classification.confidence,
            "classification_source": classification.classification_source,
            "confirmed": classification.confirmed,
            "requires_review": classification.requires_review,
            "reason": classification.reason,
            "override_reason": classification.override_reason,
            "reviewed_by": classification.reviewed_by,
            "reviewed_at": classification.reviewed_at,
            "balance_nature": classification.balance_nature,
        }
        for classification in existing_classifications
        if classification.classification_source in _PRESERVED_CLASSIFICATION_SOURCES
    ]
    for classification in existing_classifications:
        session.delete(classification)
    for model in (
        NormalizedLedger,
        BillOutstandingRecord,
        StockSummaryRecord,
        ZohoAssetReferenceRecord,
    ):
        session.execute(
            delete(model).where(
                model.tenant_id == tenant_id,
                model.engagement_id == engagement_id,
            )
        )
    _invalidate_note_reviews_after_source_refresh(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        note_numbers=affected_notes,
        actor_id=actor_id,
    )
    session.add(
        EngagementWorkflowEvent(
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            action="SOURCE_REFRESHED",
            actor_id=actor_id,
            comment=(
                "Source data refreshed; source-derived classifications and note approvals "
                "were invalidated."
            ),
        )
    )
    return preserved_snapshots


def _restore_preserved_classifications(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
    ledgers: list[NormalizedLedger],
    snapshots: list[dict[str, object]],
) -> None:
    """Re-attach accountant-owned mappings (USER_MANUAL / PRIOR_YEAR) to the
    freshly imported ledgers that share the same normalized ledger name."""
    if not snapshots:
        return
    ledgers_by_name: dict[str, NormalizedLedger] = {}
    for ledger in ledgers:
        ledgers_by_name.setdefault(_normalized_ledger_name(ledger.ledger_name), ledger)
    for snapshot in snapshots:
        ledger = ledgers_by_name.get(_normalized_ledger_name(str(snapshot["ledger_name"])))
        if ledger is None:
            continue
        session.add(
            LedgerClassification(
                ledger_id=ledger.ledger_id,
                tenant_id=tenant_id,
                engagement_id=engagement_id,
                ledger_name=ledger.ledger_name,
                icai_note=snapshot["icai_note"],
                icai_subclassification=snapshot["icai_subclassification"],
                confidence=snapshot["confidence"],
                classification_source=snapshot["classification_source"],
                confirmed=snapshot["confirmed"],
                requires_review=snapshot["requires_review"],
                reason=snapshot["reason"],
                override_reason=snapshot["override_reason"],
                reviewed_by=snapshot["reviewed_by"],
                reviewed_at=snapshot["reviewed_at"],
                closing_balance=ledger.closing_balance,
                balance_nature=snapshot["balance_nature"],
            )
        )
    session.flush()


def _normalized_ledger_name(name: str) -> str:
    return " ".join(name.split()).casefold()


def _invalidate_note_reviews_after_source_refresh(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
    note_numbers: set[int],
    actor_id: UUID,
) -> None:
    state = session.get(EngagementStateRecord, engagement_id)
    if state is not None and state.tenant_id == tenant_id:
        notes_json = dict(state.notes_json or {})
        invalidate_note_review_approvals(
            notes_json,
            note_numbers=note_numbers,
            actor_id=actor_id,
        )
        state.notes_json = notes_json
    engagement = session.scalar(
        select(Engagement).where(
            Engagement.tenant_id == tenant_id,
            Engagement.engagement_id == engagement_id,
        )
    )
    if engagement is not None and engagement.status in {
        EngagementStatus.APPROVED,
        EngagementStatus.EXPORTED,
    }:
        engagement.status = EngagementStatus.DRAFT
        engagement.approved_by = None
        engagement.approved_at = None


def _optional_money(value: Decimal | float | None) -> Decimal | None:
    if value is None:
        return None
    return _money(value)


def _money(value: Decimal | float) -> Decimal:
    return Decimal(str(value)).quantize(_CENT)
