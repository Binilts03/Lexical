from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Form, HTTPException, status
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.auth import get_current_user, require_role, resolve_tenant_id
from app.api.errors import http_error_for
from app.api.ingestions import get_object_storage
from app.api.workflow_auth import (
    require_engagement_participant,
    require_preparer_action,
    require_reviewer_action,
)
from app.application.billing import effective_subscription_status
from app.application.engagement_state import build_engagement_state
from app.application.export_generation import (
    CanonicalStateValidationError,
    generate_engagement_export,
)
from app.application.ingestion import ObjectStorage
from app.application.management_representation import build_management_representation_letter
from app.application.storage import ObjectNotFoundError, ObjectStorageError
from app.domain.exceptions import DomainError
from app.persistence.models import (
    ExportFormat,
    ExportMode,
    ExportStatus,
    GeneratedExport,
    Tenant,
    User,
    UserRole,
)
from app.persistence.session import get_session

router = APIRouter(prefix="/engine", tags=["exports"])


class ExportResponse(BaseModel):
    export_id: UUID
    tenant_id: UUID
    engagement_id: UUID
    export_format: ExportFormat
    mode: ExportMode
    status: ExportStatus
    file_name: str
    object_key: str
    sha256_hex: str
    canonical_state_sha256: str
    source_package_sha256: str
    byte_size: int
    validation_summary: str


@router.get("/engagements/{engagement_id}/management-representation-letter")
def management_representation_letter(
    engagement_id: UUID,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> Response:
    tenant_id = resolve_tenant_id(current_user)
    require_role(current_user, {UserRole.FIRM_ADMIN, UserRole.PROCESSOR, UserRole.REVIEWER})
    require_engagement_participant(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    try:
        canonical_state = build_engagement_state(
            session,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return Response(
        content=build_management_representation_letter(canonical_state),
        media_type="text/plain; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="management-representation-letter.txt"'
        },
    )


@router.post(
    "/engagements/{engagement_id}/exports",
    response_model=ExportResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_export(
    engagement_id: UUID,
    export_format: Annotated[ExportFormat, Form()],
    mode: Annotated[ExportMode, Form()],
    session: Annotated[Session, Depends(get_session)],
    storage: Annotated[ObjectStorage, Depends(get_object_storage)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> ExportResponse:
    tenant_id = resolve_tenant_id(current_user)
    if mode == ExportMode.FINAL:
        if current_user.role == UserRole.FIRM_ADMIN:
            require_engagement_participant(
                session,
                tenant_id=tenant_id,
                engagement_id=engagement_id,
                current_user=current_user,
            )
        else:
            require_reviewer_action(
                session,
                tenant_id=tenant_id,
                engagement_id=engagement_id,
                current_user=current_user,
            )
        tenant = session.get(Tenant, tenant_id)
        if tenant is not None and effective_subscription_status(tenant) == "EXPIRED":
            raise HTTPException(
                status_code=status.HTTP_402_PAYMENT_REQUIRED,
                detail=(
                    "Subscription has expired. Renew the subscription to generate final exports."
                ),
            )
    else:
        require_preparer_action(
            session,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            current_user=current_user,
        )
    try:
        export = generate_engagement_export(
            session,
            storage=storage,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            export_format=export_format,
            mode=mode,
            generated_by=current_user.user_id,
        )
    except DomainError as exc:
        raise http_error_for(exc) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except CanonicalStateValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Canonical engagement state failed internal schema validation.",
        ) from exc
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    return _export_response(export)


@router.get("/exports/{export_id}/download")
def download_export(
    export_id: UUID,
    engagement_id: UUID,
    session: Annotated[Session, Depends(get_session)],
    storage: Annotated[ObjectStorage, Depends(get_object_storage)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> Response:
    tenant_id = resolve_tenant_id(current_user)
    require_engagement_participant(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    export = session.scalar(
        select(GeneratedExport).where(
            GeneratedExport.export_id == export_id,
            GeneratedExport.tenant_id == tenant_id,
            GeneratedExport.engagement_id == engagement_id,
        )
    )
    if export is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Export not found.")
    media_type = (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        if export.export_format == ExportFormat.XLSX
        else "application/pdf"
    )
    try:
        content = storage.get_bytes(export.object_key)
    except (ObjectNotFoundError, FileNotFoundError) as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Export object not found.",
        ) from exc
    except ObjectStorageError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Export object storage is unavailable.",
        ) from exc
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{export.file_name}"'},
    )


def _export_response(export: GeneratedExport) -> ExportResponse:
    return ExportResponse(
        export_id=export.export_id,
        tenant_id=export.tenant_id,
        engagement_id=export.engagement_id,
        export_format=export.export_format,
        mode=export.mode,
        status=export.status,
        file_name=export.file_name,
        object_key=export.object_key,
        sha256_hex=export.sha256_hex,
        canonical_state_sha256=export.canonical_state_sha256,
        source_package_sha256=export.source_package_sha256,
        byte_size=export.byte_size,
        validation_summary=export.validation_summary,
    )
