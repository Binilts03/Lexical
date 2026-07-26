from __future__ import annotations

import hashlib
import json
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.application.import_persistence import persist_normalized_ledgers
from app.application.ingestion import ObjectStorage
from app.application.ingestion_processing import _persist_import_issues
from app.domain.exceptions import DomainValidationError, EntityNotFoundError
from app.domain.imports.models import ImportResult
from app.persistence.models import (
    Engagement,
    IngestionStatus,
    RawIngestion,
    RawIngestionSourceFile,
    SourceChannel,
)


def persist_connected_zoho_import(
    session: Session,
    *,
    storage: ObjectStorage,
    tenant_id: UUID,
    engagement_id: UUID,
    imported_by: UUID,
    organization_id: str,
    result: ImportResult,
    source_payload: dict,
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
    filename = f"zoho-books-{_safe_segment(organization_id)}.json"
    payload_bytes = json.dumps(source_payload, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )
    object_key = (
        f"tenants/{tenant_id}/engagements/{engagement_id}/ingestions/{ingestion_id}/zoho/{filename}"
    )
    storage.put_bytes(object_key, payload_bytes)
    ingestion = RawIngestion(
        ingestion_id=ingestion_id,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        source_channel=SourceChannel.ZOHO_API,
        status=IngestionStatus.RECEIVED,
        file_name=filename,
        object_key=object_key,
        sha256_hex=hashlib.sha256(payload_bytes).hexdigest(),
        byte_size=len(payload_bytes),
        imported_by=imported_by,
    )
    session.add(ingestion)
    session.flush()
    session.add(
        RawIngestionSourceFile(
            ingestion_id=ingestion_id,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            file_role="ZOHO_JSON",
            file_name=filename,
            object_key=object_key,
            sha256_hex=ingestion.sha256_hex,
            byte_size=ingestion.byte_size,
            is_primary=True,
        )
    )
    persist_normalized_ledgers(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion_id,
        result=result,
    )
    _persist_import_issues(session, ingestion, result.issues)
    ingestion.status = IngestionStatus.VALIDATED
    session.commit()
    session.refresh(ingestion)
    return ingestion


def _safe_segment(value: str) -> str:
    segment = Path(value or "organization").name
    safe_segment = "".join(
        character if character.isalnum() or character in {"-", "_"} else "-"
        for character in segment
    )
    return safe_segment or "organization"
