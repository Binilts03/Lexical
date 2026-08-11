from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.auth import get_current_user, resolve_tenant_id
from app.api.workflow_auth import require_engagement_participant
from app.application.ingestion import ObjectStorage
from app.application.storage import build_object_storage
from app.persistence.models import IngestionStatus, RawIngestion, SourceChannel, User
from app.persistence.session import get_session

router = APIRouter(prefix="/engine", tags=["ingestions"])


def get_object_storage() -> ObjectStorage:
    """Object storage remains available for generated exports only."""
    return build_object_storage()


class NormalizedIngestionResponse(BaseModel):
    ingestion_id: UUID
    engagement_id: UUID
    source_channel: SourceChannel
    status: IngestionStatus
    source_purpose: str | None
    source_format: str | None
    parser_version: str | None
    normalized_sha256_hex: str | None
    raw_file_retained: bool = False


@router.post("/ingestions", status_code=status.HTTP_410_GONE)
def retired_file_ingestion(
    _current_user: Annotated[User, Depends(get_current_user)],
) -> None:
    _raise_source_analysis_required()


@router.post("/ingestions/tally-package", status_code=status.HTTP_410_GONE)
def retired_tally_package_ingestion(
    _current_user: Annotated[User, Depends(get_current_user)],
) -> None:
    _raise_source_analysis_required()


@router.get("/ingestions/{ingestion_id}", response_model=NormalizedIngestionResponse)
def get_ingestion(
    ingestion_id: UUID,
    engagement_id: UUID,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> NormalizedIngestionResponse:
    tenant_id = resolve_tenant_id(current_user)
    require_engagement_participant(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    ingestion = session.scalar(
        select(RawIngestion).where(
            RawIngestion.ingestion_id == ingestion_id,
            RawIngestion.tenant_id == tenant_id,
            RawIngestion.engagement_id == engagement_id,
        )
    )
    if ingestion is None:
        raise HTTPException(status_code=404, detail="Ingestion not found.")
    return NormalizedIngestionResponse(
        ingestion_id=ingestion.ingestion_id,
        engagement_id=ingestion.engagement_id,
        source_channel=ingestion.source_channel,
        status=ingestion.status,
        source_purpose=ingestion.source_purpose,
        source_format=ingestion.source_format,
        parser_version=ingestion.parser_version,
        normalized_sha256_hex=ingestion.normalized_sha256_hex,
        raw_file_retained=bool(ingestion.object_key and ingestion.raw_purged_at is None),
    )


@router.post("/ingestions/{ingestion_id}/process", status_code=status.HTTP_410_GONE)
def retired_ingestion_processing(
    ingestion_id: UUID,
    _current_user: Annotated[User, Depends(get_current_user)],
) -> None:
    del ingestion_id
    _raise_source_analysis_required()


@router.post("/ingestions/{ingestion_id}/processing-jobs", status_code=status.HTTP_410_GONE)
def retired_ingestion_job(
    ingestion_id: UUID,
    _current_user: Annotated[User, Depends(get_current_user)],
) -> None:
    del ingestion_id
    _raise_source_analysis_required()


def _raise_source_analysis_required() -> None:
    raise HTTPException(
        status_code=status.HTTP_410_GONE,
        detail=(
            "Durable raw-file ingestion has been retired. Use the engagement Source Analysis "
            "workflow; original source files are not retained."
        ),
    )
