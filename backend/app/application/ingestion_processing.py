from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.application.classification_persistence import classify_engagement_ledgers
from app.application.import_persistence import persist_normalized_ledgers
from app.application.ingestion import ObjectStorage
from app.domain.exceptions import DomainValidationError, EntityNotFoundError
from app.domain.imports.excel_csv import parse_excel_csv_import
from app.domain.imports.models import (
    BalanceConvention,
    ImportHardBlock,
    ImportIssue,
    ImportResult,
)
from app.domain.imports.tally_xml import parse_tally_import
from app.persistence.models import (
    ClientEntity,
    Engagement,
    EngagementStatus,
    ImportIssueRecord,
    IngestionStatus,
    NormalizedLedger,
    RawIngestion,
    RawIngestionSourceFile,
    SourceChannel,
)


def process_raw_ingestion(
    session: Session,
    *,
    storage: ObjectStorage,
    tenant_id: UUID,
    engagement_id: UUID,
    ingestion_id: UUID,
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
    _require_mutable_engagement(session, tenant_id=tenant_id, engagement_id=engagement_id)
    if ingestion.status == IngestionStatus.VALIDATED:
        classify_engagement_ledgers(
            session,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
        )
        session.commit()
        return _persisted_ledgers(
            session,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            ingestion_id=ingestion_id,
        )

    ingestion.status = IngestionStatus.PROCESSING
    session.commit()

    try:
        result = _parse_supported_ingestion(
            session,
            ingestion,
            storage,
        )
        rows = persist_normalized_ledgers(
            session,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            ingestion_id=ingestion_id,
            result=result,
        )
        classify_engagement_ledgers(
            session,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
        )
        _persist_import_issues(session, ingestion, result.issues)
        ingestion.status = IngestionStatus.VALIDATED
        session.commit()
        return rows
    except ImportHardBlock as exc:
        _persist_import_issues(session, ingestion, [exc.issue])
        ingestion.status = IngestionStatus.REJECTED
        session.commit()
        raise DomainValidationError(f"{exc.issue.code}: {exc.issue.message}") from exc
    except Exception as exc:
        session.rollback()
        ingestion = session.scalar(
            select(RawIngestion).where(
                RawIngestion.ingestion_id == ingestion_id,
                RawIngestion.tenant_id == tenant_id,
                RawIngestion.engagement_id == engagement_id,
            )
        )
        if ingestion is not None:
            ingestion.status = IngestionStatus.FAILED
            session.commit()
        if isinstance(exc, ValueError):
            raise
        raise DomainValidationError(str(exc)) from exc


def _parse_supported_ingestion(
    session: Session,
    ingestion: RawIngestion,
    storage: ObjectStorage,
) -> ImportResult:
    if ingestion.source_channel in {SourceChannel.EXCEL, SourceChannel.CSV}:
        content = storage.get_bytes(ingestion.object_key)
        return parse_excel_csv_import(
            ingestion.file_name,
            content,
            positive_values_represent=(
                BalanceConvention(ingestion.balance_convention)
                if ingestion.balance_convention
                else None
            ),
        )
    if ingestion.source_channel == SourceChannel.TALLY_XML:
        engagement, entity = _get_engagement_entity(session, ingestion)
        files = _source_file_bytes(session, storage, ingestion)
        trial_balance_xml = files.get("TRIAL_BALANCE")
        ledger_master_xml = files.get("LEDGER_MASTER") or (
            None if trial_balance_xml is not None else storage.get_bytes(ingestion.object_key)
        )
        return parse_tally_import(
            engagement_period_end=engagement.period_end,
            entity_constitution=entity.constitution,
            trial_balance_xml=trial_balance_xml,
            ledger_master_xml=ledger_master_xml,
            bills_receivable_xml=files.get("BILLS_RECEIVABLE"),
            bills_payable_xml=files.get("BILLS_PAYABLE"),
            stock_summary_xml=files.get("STOCK_SUMMARY"),
        )
    if ingestion.source_channel == SourceChannel.TALLY_NCE_XML:
        engagement, entity = _get_engagement_entity(session, ingestion)
        files = _source_file_bytes(session, storage, ingestion)
        nce_xml = files.get("NCE_XML") or storage.get_bytes(ingestion.object_key)
        return parse_tally_import(
            engagement_period_end=engagement.period_end,
            entity_constitution=entity.constitution,
            nce_xml=nce_xml,
            bills_receivable_xml=files.get("BILLS_RECEIVABLE"),
            bills_payable_xml=files.get("BILLS_PAYABLE"),
            stock_summary_xml=files.get("STOCK_SUMMARY"),
        )
    raise DomainValidationError(
        f"Unsupported file-backed source channel: {ingestion.source_channel.value}."
    )


def _source_file_bytes(
    session: Session,
    storage: ObjectStorage,
    ingestion: RawIngestion,
) -> dict[str, bytes]:
    rows = session.scalars(
        select(RawIngestionSourceFile).where(
            RawIngestionSourceFile.tenant_id == ingestion.tenant_id,
            RawIngestionSourceFile.engagement_id == ingestion.engagement_id,
            RawIngestionSourceFile.ingestion_id == ingestion.ingestion_id,
        )
    )
    return {row.file_role: storage.get_bytes(row.object_key) for row in rows}


def _get_engagement_entity(
    session: Session,
    ingestion: RawIngestion,
) -> tuple[Engagement, ClientEntity]:
    row = session.execute(
        select(Engagement, ClientEntity)
        .join(ClientEntity, ClientEntity.entity_id == Engagement.entity_id)
        .where(
            Engagement.engagement_id == ingestion.engagement_id,
            Engagement.tenant_id == ingestion.tenant_id,
            ClientEntity.tenant_id == ingestion.tenant_id,
        )
    ).one_or_none()
    if row is None:
        raise EntityNotFoundError("Engagement entity context not found for Tally XML import.")
    engagement, entity = row
    return engagement, entity


def _persist_import_issues(
    session: Session,
    ingestion: RawIngestion,
    issues: list[ImportIssue],
) -> None:
    session.execute(
        delete(ImportIssueRecord).where(
            ImportIssueRecord.ingestion_id == ingestion.ingestion_id,
        )
    )
    session.add_all(
        ImportIssueRecord(
            ingestion_id=ingestion.ingestion_id,
            tenant_id=ingestion.tenant_id,
            engagement_id=ingestion.engagement_id,
            code=issue.code,
            severity=issue.severity.value,
            message=issue.message,
            difference=_optional_money(issue.difference),
        )
        for issue in issues
    )


def _persisted_ledgers(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
    ingestion_id: UUID,
) -> list[NormalizedLedger]:
    return list(
        session.scalars(
            select(NormalizedLedger).where(
                NormalizedLedger.tenant_id == tenant_id,
                NormalizedLedger.engagement_id == engagement_id,
                NormalizedLedger.ingestion_id == ingestion_id,
            )
        )
    )


def _optional_money(value: float | None) -> Decimal | None:
    if value is None:
        return None
    return Decimal(str(value))


def _require_mutable_engagement(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
) -> None:
    # Lock the engagement row for the duration of the processing transaction
    # so concurrent processing jobs serialize instead of double-importing.
    # (SQLite ignores FOR UPDATE; on PostgreSQL this takes a row lock.)
    engagement = session.scalar(
        select(Engagement)
        .where(
            Engagement.tenant_id == tenant_id,
            Engagement.engagement_id == engagement_id,
        )
        .with_for_update()
    )
    if engagement is None:
        raise EntityNotFoundError("Engagement not found.")
    if engagement.status not in {EngagementStatus.DRAFT, EngagementStatus.IN_REVIEW}:
        raise ValueError(
            "Engagement is approved or exported. Reopen it explicitly before changing source data."
        )
