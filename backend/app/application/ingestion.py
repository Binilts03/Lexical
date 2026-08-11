from __future__ import annotations

import hashlib
from collections.abc import MutableMapping
from pathlib import Path
from typing import Protocol
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.exceptions import EntityNotFoundError
from app.domain.imports.models import BalanceConvention
from app.persistence.models import (
    Engagement,
    IngestionStatus,
    RawIngestion,
    RawIngestionSourceFile,
    SourceChannel,
)

TALLY_FILE_ROLES = {
    "TRIAL_BALANCE",
    "LEDGER_MASTER",
    "NCE_XML",
    "BILLS_RECEIVABLE",
    "BILLS_PAYABLE",
    "STOCK_SUMMARY",
}


class ObjectStorage(Protocol):
    def put_bytes(self, key: str, content: bytes) -> None: ...

    def get_bytes(self, key: str) -> bytes: ...

    def delete_bytes(self, key: str) -> None: ...


class InMemoryObjectStorage:
    def __init__(self) -> None:
        self.objects: MutableMapping[str, bytes] = {}

    def put_bytes(self, key: str, content: bytes) -> None:
        self.objects[key] = content

    def get_bytes(self, key: str) -> bytes:
        try:
            return self.objects[key]
        except KeyError as exc:
            raise FileNotFoundError(f"Object storage key not found: {key}") from exc

    def delete_bytes(self, key: str) -> None:
        self.objects.pop(key, None)


def receive_raw_ingestion(
    session: Session,
    *,
    storage: ObjectStorage,
    tenant_id: UUID,
    engagement_id: UUID,
    imported_by: UUID,
    source_channel: SourceChannel,
    filename: str,
    content: bytes,
    positive_values_represent: BalanceConvention | None = None,
) -> RawIngestion:
    engagement = session.scalar(
        select(Engagement).where(
            Engagement.engagement_id == engagement_id,
            Engagement.tenant_id == tenant_id,
        )
    )
    if engagement is None:
        raise EntityNotFoundError("Engagement does not belong to tenant.")

    ingestion_id = uuid4()
    safe_filename = Path(filename or "raw-upload.bin").name or "raw-upload.bin"
    object_key = (
        f"tenants/{tenant_id}/engagements/{engagement_id}/ingestions/{ingestion_id}/{safe_filename}"
    )
    storage.put_bytes(object_key, content)

    ingestion = RawIngestion(
        ingestion_id=ingestion_id,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        source_channel=source_channel,
        status=IngestionStatus.RECEIVED,
        file_name=safe_filename,
        object_key=object_key,
        sha256_hex=hashlib.sha256(content).hexdigest(),
        byte_size=len(content),
        balance_convention=(
            positive_values_represent.value if positive_values_represent is not None else None
        ),
        imported_by=imported_by,
    )
    session.add(ingestion)
    session.commit()
    session.refresh(ingestion)
    return ingestion


def receive_tally_package_ingestion(
    session: Session,
    *,
    storage: ObjectStorage,
    tenant_id: UUID,
    engagement_id: UUID,
    imported_by: UUID,
    files: dict[str, tuple[str, bytes]],
) -> RawIngestion:
    engagement = session.scalar(
        select(Engagement).where(
            Engagement.engagement_id == engagement_id,
            Engagement.tenant_id == tenant_id,
        )
    )
    if engagement is None:
        raise EntityNotFoundError("Engagement does not belong to tenant.")
    if not ({"TRIAL_BALANCE", "NCE_XML", "LEDGER_MASTER"} & set(files)):
        raise ValueError(
            "Upload trial balance XML, Tally NCE XML, or ledger master XML as the "
            "primary package file."
        )
    unknown_roles = set(files) - TALLY_FILE_ROLES
    if unknown_roles:
        raise ValueError(
            f"Unsupported Tally package file roles: {', '.join(sorted(unknown_roles))}."
        )

    primary_role = next(
        role for role in ("TRIAL_BALANCE", "NCE_XML", "LEDGER_MASTER") if role in files
    )
    source_channel = (
        SourceChannel.TALLY_XML
        if primary_role in {"TRIAL_BALANCE", "LEDGER_MASTER"}
        else SourceChannel.TALLY_NCE_XML
    )
    primary_filename, primary_content = files[primary_role]
    ingestion = _raw_ingestion_row(
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        imported_by=imported_by,
        source_channel=source_channel,
        filename=primary_filename,
        content=primary_content,
    )
    session.add(ingestion)
    session.flush()
    storage.put_bytes(ingestion.object_key, primary_content)
    for role, (filename, content) in files.items():
        session.add(
            _source_file_row(
                storage=storage,
                ingestion=ingestion,
                file_role=role,
                filename=filename,
                content=content,
                is_primary=role == primary_role,
                object_key_override=(ingestion.object_key if role == primary_role else None),
            )
        )
    session.commit()
    session.refresh(ingestion)
    return ingestion


def _raw_ingestion_row(
    *,
    tenant_id: UUID,
    engagement_id: UUID,
    imported_by: UUID,
    source_channel: SourceChannel,
    filename: str,
    content: bytes,
) -> RawIngestion:
    ingestion_id = uuid4()
    safe_filename = Path(filename or "raw-upload.bin").name or "raw-upload.bin"
    object_key = (
        f"tenants/{tenant_id}/engagements/{engagement_id}/ingestions/{ingestion_id}/{safe_filename}"
    )
    return RawIngestion(
        ingestion_id=ingestion_id,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        source_channel=source_channel,
        status=IngestionStatus.RECEIVED,
        file_name=safe_filename,
        object_key=object_key,
        sha256_hex=hashlib.sha256(content).hexdigest(),
        byte_size=len(content),
        imported_by=imported_by,
    )


def _source_file_row(
    *,
    storage: ObjectStorage,
    ingestion: RawIngestion,
    file_role: str,
    filename: str,
    content: bytes,
    is_primary: bool,
    object_key_override: str | None = None,
) -> RawIngestionSourceFile:
    safe_filename = Path(filename or f"{file_role.lower()}.xml").name or f"{file_role.lower()}.xml"
    if object_key_override is not None:
        # The primary package file is already stored under the ingestion's
        # object key; reference it instead of storing a duplicate copy.
        object_key = object_key_override
    else:
        object_key = (
            f"tenants/{ingestion.tenant_id}/engagements/{ingestion.engagement_id}/"
            f"ingestions/{ingestion.ingestion_id}/{file_role.lower()}/{safe_filename}"
        )
        storage.put_bytes(object_key, content)
    return RawIngestionSourceFile(
        ingestion_id=ingestion.ingestion_id,
        tenant_id=ingestion.tenant_id,
        engagement_id=ingestion.engagement_id,
        file_role=file_role,
        file_name=safe_filename,
        object_key=object_key,
        sha256_hex=hashlib.sha256(content).hexdigest(),
        byte_size=len(content),
        is_primary=is_primary,
    )
