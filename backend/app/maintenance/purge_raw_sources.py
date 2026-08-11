from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.application.ingestion import ObjectStorage
from app.persistence.models import RawIngestion, RawIngestionSourceFile


@dataclass(frozen=True)
class RawSourcePurgeReceipt:
    dry_run: bool
    ingestion_count: int
    source_file_count: int
    object_count: int


def purge_legacy_raw_sources(
    session: Session,
    storage: ObjectStorage,
    *,
    tenant_id: UUID,
    engagement_id: UUID | None = None,
    dry_run: bool = True,
) -> RawSourcePurgeReceipt:
    ingestion_filters = [RawIngestion.tenant_id == tenant_id]
    source_file_filters = [RawIngestionSourceFile.tenant_id == tenant_id]
    if engagement_id is not None:
        ingestion_filters.append(RawIngestion.engagement_id == engagement_id)
        source_file_filters.append(RawIngestionSourceFile.engagement_id == engagement_id)
    ingestions = list(session.scalars(select(RawIngestion).where(*ingestion_filters)))
    source_files = list(session.scalars(select(RawIngestionSourceFile).where(*source_file_filters)))
    object_keys = {
        key
        for key in [
            *(row.object_key for row in ingestions),
            *(row.object_key for row in source_files),
        ]
        if key
    }
    receipt = RawSourcePurgeReceipt(
        dry_run=dry_run,
        ingestion_count=len(ingestions),
        source_file_count=len(source_files),
        object_count=len(object_keys),
    )
    if dry_run:
        return receipt

    for object_key in sorted(object_keys):
        storage.delete_bytes(object_key)
    for source_file in source_files:
        session.delete(source_file)
    purged_at = datetime.now(UTC)
    for ingestion in ingestions:
        ingestion.file_name = None
        ingestion.object_key = None
        ingestion.sha256_hex = None
        ingestion.byte_size = None
        ingestion.raw_purged_at = purged_at
    session.commit()
    return receipt
