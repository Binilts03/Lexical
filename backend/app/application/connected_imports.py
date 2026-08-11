from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.application.import_persistence import persist_normalized_ledgers
from app.application.ingestion_processing import _persist_import_issues
from app.domain.exceptions import DomainValidationError, EntityNotFoundError
from app.domain.imports.models import ImportResult
from app.persistence.models import (
    Engagement,
    IngestionStatus,
    RawIngestion,
    SourceChannel,
)


def persist_connected_zoho_import(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
    imported_by: UUID,
    result: ImportResult,
) -> RawIngestion:
    engagement = session.scalar(
        select(Engagement).where(
            Engagement.engagement_id == engagement_id,
            Engagement.tenant_id == tenant_id,
        )
    )
    if engagement is None:
        raise EntityNotFoundError("Engagement does not belong to tenant.")
    if result.source_channel != SourceChannel.ZOHO_API:
        raise DomainValidationError("Connected Zoho persistence requires a Zoho import result.")

    ingestion_id = uuid4()
    confirmed_at = datetime.now(UTC)
    ingestion = RawIngestion(
        ingestion_id=ingestion_id,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        source_channel=SourceChannel.ZOHO_API,
        status=IngestionStatus.VALIDATED,
        file_name=None,
        object_key=None,
        sha256_hex=None,
        byte_size=None,
        analysis_id=uuid4(),
        source_purpose="CURRENT_TRIAL_BALANCE",
        source_format="ZOHO_CONNECTED",
        parser_version="zoho-v1",
        normalized_sha256_hex=_normalized_result_sha256(result),
        raw_purged_at=confirmed_at,
        confirmed_by=imported_by,
        confirmed_at=confirmed_at,
        imported_by=imported_by,
    )
    session.add(ingestion)
    session.flush()
    persist_normalized_ledgers(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion_id,
        result=result,
    )
    _persist_import_issues(session, ingestion, result.issues)
    session.commit()
    session.refresh(ingestion)
    return ingestion


def _normalized_result_sha256(result: ImportResult) -> str:
    normalized = {
        "ledgers": [
            {
                "ledger_name": row.ledger_name,
                "source_parent_group": row.source_parent_group,
                "source_account_type": row.source_account_type,
                "opening_balance": row.opening_balance,
                "closing_balance": row.closing_balance,
            }
            for row in result.ledgers
        ],
        "trade_receivables": len(result.trade_receivables),
        "trade_payables": len(result.trade_payables),
        "stock_summary": len(result.stock_summary),
        "asset_references": len(result.asset_references),
    }
    payload = json.dumps(normalized, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()
