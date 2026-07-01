from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Form, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.auth import get_current_user, require_role, require_same_tenant
from app.api.workflow_auth import (
    require_engagement_participant,
    require_mutable_engagement,
    require_preparer_action,
    require_reviewer_action,
)
from app.application.classification_persistence import (
    apply_classification_override,
    approve_classification_mapping,
    classify_engagement_ledgers,
    list_classification_review_queue,
)
from app.persistence.models import (
    ClassificationConfidence,
    ClassificationSource,
    LedgerClassification,
    User,
    UserRole,
)
from app.persistence.session import get_session

router = APIRouter(prefix="/engine", tags=["classifications"])


class ClassificationResponse(BaseModel):
    ledger_id: UUID
    ledger_name: str
    icai_note: str
    icai_subclassification: str | None
    confidence: ClassificationConfidence
    classification_source: ClassificationSource
    confirmed: bool
    requires_review: bool
    reason: str
    closing_balance: str
    balance_nature: str
    override_reason: str | None
    reviewed_by: UUID | None


class ClassificationGenerateResponse(BaseModel):
    engagement_id: UUID
    unclassified_balance: str
    classifications: list[ClassificationResponse]


class ClassificationOverrideRequest(BaseModel):
    tenant_id: UUID
    icai_note: str
    icai_subclassification: str | None = None
    reason: str


class ClassificationApproveRequest(BaseModel):
    tenant_id: UUID
    reason: str


@router.post(
    "/engagements/{engagement_id}/classifications/generate",
    response_model=ClassificationGenerateResponse,
)
def generate_classifications(
    engagement_id: UUID,
    tenant_id: Annotated[UUID, Form()],
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> ClassificationGenerateResponse:
    require_same_tenant(current_user, tenant_id)
    require_preparer_action(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    require_mutable_engagement(session, tenant_id=tenant_id, engagement_id=engagement_id)
    summary = classify_engagement_ledgers(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )
    return ClassificationGenerateResponse(
        engagement_id=engagement_id,
        unclassified_balance=_decimal_string(summary.unclassified_balance),
        classifications=[
            _classification_response(classification)
            for classification in summary.classifications
        ],
    )


@router.get(
    "/engagements/{engagement_id}/classifications/review-queue",
    response_model=list[ClassificationResponse],
)
def classification_review_queue(
    engagement_id: UUID,
    tenant_id: UUID,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> list[ClassificationResponse]:
    require_same_tenant(current_user, tenant_id)
    require_engagement_participant(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    return [
        _classification_response(classification)
        for classification in list_classification_review_queue(
            session,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
        )
    ]


@router.post(
    "/engagements/{engagement_id}/classifications/{ledger_id}/approve",
    response_model=ClassificationResponse,
)
def approve_classification(
    engagement_id: UUID,
    ledger_id: UUID,
    payload: ClassificationApproveRequest,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> ClassificationResponse:
    require_same_tenant(current_user, payload.tenant_id)
    require_role(current_user, {UserRole.FIRM_ADMIN, UserRole.REVIEWER})
    require_reviewer_action(
        session,
        tenant_id=payload.tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    require_mutable_engagement(
        session,
        tenant_id=payload.tenant_id,
        engagement_id=engagement_id,
    )
    try:
        classification = approve_classification_mapping(
            session,
            tenant_id=payload.tenant_id,
            engagement_id=engagement_id,
            ledger_id=ledger_id,
            reviewer_id=current_user.user_id,
            reason=payload.reason,
        )
    except ValueError as exc:
        status_code = (
            status.HTTP_422_UNPROCESSABLE_ENTITY
            if "Unclassified" in str(exc)
            else status.HTTP_404_NOT_FOUND
        )
        raise HTTPException(status_code=status_code, detail=str(exc)) from exc
    return _classification_response(classification)


@router.patch(
    "/engagements/{engagement_id}/classifications/{ledger_id}",
    response_model=ClassificationResponse,
)
def override_classification(
    engagement_id: UUID,
    ledger_id: UUID,
    payload: ClassificationOverrideRequest,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> ClassificationResponse:
    require_same_tenant(current_user, payload.tenant_id)
    require_role(current_user, {UserRole.FIRM_ADMIN, UserRole.REVIEWER})
    require_reviewer_action(
        session,
        tenant_id=payload.tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    require_mutable_engagement(
        session,
        tenant_id=payload.tenant_id,
        engagement_id=engagement_id,
    )
    try:
        classification = apply_classification_override(
            session,
            tenant_id=payload.tenant_id,
            engagement_id=engagement_id,
            ledger_id=ledger_id,
            reviewer_id=current_user.user_id,
            icai_note=payload.icai_note,
            icai_subclassification=payload.icai_subclassification,
            reason=payload.reason,
        )
    except ValueError as exc:
        status_code = (
            status.HTTP_422_UNPROCESSABLE_ENTITY
            if "Unsupported ICAI note code" in str(exc)
            else status.HTTP_404_NOT_FOUND
        )
        raise HTTPException(
            status_code=status_code,
            detail=str(exc),
        ) from exc
    return _classification_response(classification)


def _classification_response(classification: LedgerClassification) -> ClassificationResponse:
    return ClassificationResponse(
        ledger_id=classification.ledger_id,
        ledger_name=classification.ledger_name,
        icai_note=classification.icai_note,
        icai_subclassification=classification.icai_subclassification,
        confidence=classification.confidence,
        classification_source=classification.classification_source,
        confirmed=classification.confirmed,
        requires_review=classification.requires_review,
        reason=classification.reason,
        closing_balance=_decimal_string(classification.closing_balance),
        balance_nature=classification.balance_nature,
        override_reason=classification.override_reason,
        reviewed_by=classification.reviewed_by,
    )


def _decimal_string(value: Decimal) -> str:
    return f"{value:.2f}"
