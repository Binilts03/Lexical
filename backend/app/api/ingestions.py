from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.auth import get_current_user, resolve_tenant_id
from app.api.errors import http_error_for
from app.api.upload_utils import (
    TALLY_PACKAGE_EXTENSIONS,
    read_limited_upload,
    validate_source_channel_extension,
    validate_upload_extension,
)
from app.api.workflow_auth import (
    require_engagement_participant,
    require_mutable_engagement,
    require_preparer_action,
)
from app.application.ingestion import (
    ObjectStorage,
    receive_raw_ingestion,
    receive_tally_package_ingestion,
)
from app.application.ingestion_processing import process_raw_ingestion
from app.application.ingestion_processing_jobs import enqueue_ingestion_processing
from app.application.storage import build_object_storage
from app.core.config import get_settings
from app.domain.exceptions import DomainError
from app.domain.imports.common import require_preprocessing_acknowledgement
from app.domain.imports.models import BalanceConvention, ImportHardBlock
from app.persistence.models import (
    IngestionProcessingJob,
    IngestionProcessingJobStatus,
    IngestionStatus,
    NormalizedLedger,
    RawIngestion,
    RawIngestionSourceFile,
    SourceChannel,
    User,
)
from app.persistence.session import get_session

router = APIRouter(prefix="/engine", tags=["ingestions"])


def get_object_storage() -> ObjectStorage:
    return build_object_storage()


class RawIngestionSourceFileResponse(BaseModel):
    source_file_id: UUID
    file_role: str
    file_name: str
    object_key: str
    sha256_hex: str
    byte_size: int
    is_primary: bool


class RawIngestionResponse(BaseModel):
    ingestion_id: UUID
    tenant_id: UUID
    engagement_id: UUID
    source_channel: SourceChannel
    status: IngestionStatus
    file_name: str
    object_key: str
    sha256_hex: str
    byte_size: int
    balance_convention: str | None = None
    source_files: list[RawIngestionSourceFileResponse] = []


class NormalizedLedgerResponse(BaseModel):
    ledger_id: UUID
    ledger_name: str
    source_parent_group: str | None
    source_account_type: str | None
    opening_balance: str | None
    closing_balance: str


class ProcessIngestionResponse(BaseModel):
    ingestion_id: UUID
    status: IngestionStatus
    ledgers: list[NormalizedLedgerResponse]


class ProcessingJobResponse(BaseModel):
    job_id: UUID
    ingestion_id: UUID
    tenant_id: UUID
    engagement_id: UUID
    status: IngestionProcessingJobStatus
    attempts: int
    last_error: str | None


@router.post(
    "/ingestions",
    response_model=RawIngestionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_ingestion(
    engagement_id: Annotated[UUID, Form()],
    imported_by: Annotated[UUID, Form()],
    source_channel: Annotated[SourceChannel, Form()],
    file: Annotated[UploadFile, File()],
    session: Annotated[Session, Depends(get_session)],
    storage: Annotated[ObjectStorage, Depends(get_object_storage)],
    current_user: Annotated[User, Depends(get_current_user)],
    positive_values_represent: Annotated[BalanceConvention | None, Form()] = None,
    preprocessing_acknowledged: Annotated[bool, Form()] = False,
    tenant_id: Annotated[UUID | None, Form()] = None,
) -> RawIngestionResponse:
    tenant_id = resolve_tenant_id(current_user, tenant_id)
    require_preparer_action(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    require_mutable_engagement(session, tenant_id=tenant_id, engagement_id=engagement_id)
    if source_channel == SourceChannel.ZOHO_API:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Zoho API imports must use a connected Zoho workflow, not file upload.",
        )
    if current_user.user_id != imported_by:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Authenticated user must match imported_by.",
        )
    try:
        require_preprocessing_acknowledgement(preprocessing_acknowledged)
    except ImportHardBlock as exc:
        raise _import_hard_block_http_error(exc) from exc
    validate_source_channel_extension(source_channel, file.filename)
    try:
        ingestion = receive_raw_ingestion(
            session,
            storage=storage,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            imported_by=imported_by,
            source_channel=source_channel,
            filename=file.filename or "raw-upload.bin",
            content=await read_limited_upload(file),
            positive_values_represent=positive_values_represent,
        )
    except DomainError as exc:
        raise http_error_for(exc) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    return RawIngestionResponse(
        ingestion_id=ingestion.ingestion_id,
        tenant_id=ingestion.tenant_id,
        engagement_id=ingestion.engagement_id,
        source_channel=ingestion.source_channel,
        status=ingestion.status,
        file_name=ingestion.file_name,
        object_key=ingestion.object_key,
        sha256_hex=ingestion.sha256_hex,
        byte_size=ingestion.byte_size,
        balance_convention=ingestion.balance_convention,
        source_files=[],
    )


@router.post(
    "/ingestions/tally-package",
    response_model=RawIngestionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_tally_package_ingestion(
    engagement_id: Annotated[UUID, Form()],
    imported_by: Annotated[UUID, Form()],
    session: Annotated[Session, Depends(get_session)],
    storage: Annotated[ObjectStorage, Depends(get_object_storage)],
    current_user: Annotated[User, Depends(get_current_user)],
    trial_balance: Annotated[UploadFile | None, File()] = None,
    ledger_master: Annotated[UploadFile | None, File()] = None,
    nce_xml: Annotated[UploadFile | None, File()] = None,
    bills_receivable: Annotated[UploadFile | None, File()] = None,
    bills_payable: Annotated[UploadFile | None, File()] = None,
    stock_summary: Annotated[UploadFile | None, File()] = None,
    preprocessing_acknowledged: Annotated[bool, Form()] = False,
    tenant_id: Annotated[UUID | None, Form()] = None,
) -> RawIngestionResponse:
    tenant_id = resolve_tenant_id(current_user, tenant_id)
    require_preparer_action(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    require_mutable_engagement(session, tenant_id=tenant_id, engagement_id=engagement_id)
    if current_user.user_id != imported_by:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Authenticated user must match imported_by.",
        )
    try:
        require_preprocessing_acknowledgement(preprocessing_acknowledged)
    except ImportHardBlock as exc:
        raise _import_hard_block_http_error(exc) from exc
    files: dict[str, tuple[str, bytes]] = {}
    for role, upload in {
        "TRIAL_BALANCE": trial_balance,
        "LEDGER_MASTER": ledger_master,
        "NCE_XML": nce_xml,
        "BILLS_RECEIVABLE": bills_receivable,
        "BILLS_PAYABLE": bills_payable,
        "STOCK_SUMMARY": stock_summary,
    }.items():
        if upload is not None:
            if len(files) >= get_settings().max_tally_package_files:
                raise HTTPException(
                    status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                    detail="Tally package contains more files than the configured limit.",
                )
            filename = upload.filename or f"{role.lower()}.xml"
            validate_upload_extension(filename, TALLY_PACKAGE_EXTENSIONS)
            files[role] = (filename, await read_limited_upload(upload))
    try:
        ingestion = receive_tally_package_ingestion(
            session,
            storage=storage,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            imported_by=imported_by,
            files=files,
        )
    except DomainError as exc:
        raise http_error_for(exc) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    return _raw_ingestion_response(ingestion, session=session)


@router.get("/ingestions/{ingestion_id}", response_model=RawIngestionResponse)
def get_ingestion(
    ingestion_id: UUID,
    engagement_id: UUID,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
    tenant_id: UUID | None = None,
) -> RawIngestionResponse:
    tenant_id = resolve_tenant_id(current_user, tenant_id)
    require_engagement_participant(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    ingestion = _scoped_ingestion(session, ingestion_id, tenant_id, engagement_id)
    return _raw_ingestion_response(ingestion, session=session)


@router.post("/ingestions/{ingestion_id}/process", response_model=ProcessIngestionResponse)
def process_ingestion(
    ingestion_id: UUID,
    engagement_id: Annotated[UUID, Form()],
    session: Annotated[Session, Depends(get_session)],
    storage: Annotated[ObjectStorage, Depends(get_object_storage)],
    current_user: Annotated[User, Depends(get_current_user)],
    tenant_id: Annotated[UUID | None, Form()] = None,
) -> ProcessIngestionResponse:
    tenant_id = resolve_tenant_id(current_user, tenant_id)
    require_preparer_action(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    require_mutable_engagement(session, tenant_id=tenant_id, engagement_id=engagement_id)
    try:
        ledgers = process_raw_ingestion(
            session,
            storage=storage,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            ingestion_id=ingestion_id,
        )
    except DomainError as exc:
        raise http_error_for(exc) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    ingestion = _scoped_ingestion(session, ingestion_id, tenant_id, engagement_id)
    return ProcessIngestionResponse(
        ingestion_id=ingestion.ingestion_id,
        status=ingestion.status,
        ledgers=[_normalized_ledger_response(ledger) for ledger in ledgers],
    )


@router.post(
    "/ingestions/{ingestion_id}/processing-jobs",
    response_model=ProcessingJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def create_processing_job(
    ingestion_id: UUID,
    engagement_id: Annotated[UUID, Form()],
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
    tenant_id: Annotated[UUID | None, Form()] = None,
) -> ProcessingJobResponse:
    tenant_id = resolve_tenant_id(current_user, tenant_id)
    require_preparer_action(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    require_mutable_engagement(session, tenant_id=tenant_id, engagement_id=engagement_id)
    try:
        job = enqueue_ingestion_processing(
            session,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            ingestion_id=ingestion_id,
        )
    except DomainError as exc:
        raise http_error_for(exc) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    return _processing_job_response(job)


def _scoped_ingestion(
    session: Session,
    ingestion_id: UUID,
    tenant_id: UUID,
    engagement_id: UUID,
) -> RawIngestion:
    ingestion = session.scalar(
        select(RawIngestion).where(
            RawIngestion.ingestion_id == ingestion_id,
            RawIngestion.tenant_id == tenant_id,
            RawIngestion.engagement_id == engagement_id,
        )
    )
    if ingestion is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Ingestion not found.",
        )
    return ingestion


def _raw_ingestion_response(
    ingestion: RawIngestion,
    *,
    session: Session | None = None,
) -> RawIngestionResponse:
    source_files = [] if session is None else _source_file_responses(session, ingestion)
    return RawIngestionResponse(
        ingestion_id=ingestion.ingestion_id,
        tenant_id=ingestion.tenant_id,
        engagement_id=ingestion.engagement_id,
        source_channel=ingestion.source_channel,
        status=ingestion.status,
        file_name=ingestion.file_name,
        object_key=ingestion.object_key,
        sha256_hex=ingestion.sha256_hex,
        byte_size=ingestion.byte_size,
        balance_convention=ingestion.balance_convention,
        source_files=source_files,
    )


def _import_hard_block_http_error(exc: ImportHardBlock) -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={
            "code": exc.issue.code,
            "severity": exc.issue.severity,
            "message": exc.issue.message,
            "difference": exc.issue.difference,
        },
    )


def _source_file_responses(
    session: Session,
    ingestion: RawIngestion,
) -> list[RawIngestionSourceFileResponse]:
    rows = session.scalars(
        select(RawIngestionSourceFile)
        .where(
            RawIngestionSourceFile.ingestion_id == ingestion.ingestion_id,
            RawIngestionSourceFile.tenant_id == ingestion.tenant_id,
            RawIngestionSourceFile.engagement_id == ingestion.engagement_id,
        )
        .order_by(RawIngestionSourceFile.file_role)
    )
    return [
        RawIngestionSourceFileResponse(
            source_file_id=row.source_file_id,
            file_role=row.file_role,
            file_name=row.file_name,
            object_key=row.object_key,
            sha256_hex=row.sha256_hex,
            byte_size=row.byte_size,
            is_primary=row.is_primary,
        )
        for row in rows
    ]


def _normalized_ledger_response(ledger: NormalizedLedger) -> NormalizedLedgerResponse:
    return NormalizedLedgerResponse(
        ledger_id=ledger.ledger_id,
        ledger_name=ledger.ledger_name,
        source_parent_group=ledger.source_parent_group,
        source_account_type=ledger.source_account_type,
        opening_balance=str(ledger.opening_balance) if ledger.opening_balance is not None else None,
        closing_balance=str(ledger.closing_balance),
    )


def _processing_job_response(job: IngestionProcessingJob) -> ProcessingJobResponse:
    return ProcessingJobResponse(
        job_id=job.job_id,
        ingestion_id=job.ingestion_id,
        tenant_id=job.tenant_id,
        engagement_id=job.engagement_id,
        status=job.status,
        attempts=job.attempts,
        last_error=job.last_error,
    )
