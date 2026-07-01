from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.auth import get_current_user, require_same_tenant
from app.api.workflow_auth import (
    require_engagement_participant,
    require_mutable_engagement,
    require_preparer_action,
    require_reviewer_action,
)
from app.application.engagement_state import (
    build_engagement_state,
    override_validation_blocker,
    update_note_review_status,
    upsert_engagement_state,
)
from app.application.roll_forward import (
    list_prior_engagement_candidates,
    preview_roll_forward,
    roll_forward_engagement,
)
from app.domain.schema_registry import validate_engagement_state
from app.persistence.models import Engagement, User, UserRole
from app.persistence.session import get_session

router = APIRouter(prefix="/engine", tags=["engagement-state"])


class PreparationOwnershipProfileRequest(BaseModel):
    model: Literal["PROPRIETOR", "PARTNERS", "KARTA", "TRUSTEES", "MEMBERS", "OWNERS"] | None = None
    has_current_accounts: bool | None = None


class PreparationOperationsProfileRequest(BaseModel):
    sells_goods: bool | None = None
    provides_services: bool | None = None
    has_inventory: bool | None = None
    trades_goods: bool | None = None
    manufactures_goods: bool | None = None


class PreparationProfileRequest(BaseModel):
    ownership: PreparationOwnershipProfileRequest = Field(
        default_factory=PreparationOwnershipProfileRequest
    )
    operations: PreparationOperationsProfileRequest = Field(
        default_factory=PreparationOperationsProfileRequest
    )


class ComparativeBalancesRequest(BaseModel):
    by_ledger_id: dict[str, Decimal | None] = Field(default_factory=dict)
    by_ledger_name: dict[str, Decimal | None] = Field(default_factory=dict)


class EngagementStateUpdateRequest(BaseModel):
    tenant_id: UUID
    comparative_source: str | None = None
    comparative_balances: ComparativeBalancesRequest | None = None
    rounding_basis: str | None = None
    is_first_year: bool | None = None
    is_msme: bool | None = None
    as18_as28_exempt: bool | None = None
    as22_deferred_tax_exemption_availed: bool | None = None
    cash_flow_included: bool | None = None
    cash_flow_decline_reason: str | None = None
    cash_flow_statement: dict | None = None
    nce_format_confirmed: bool | None = None
    msme_exemptions_availed: list[str] | None = None
    preparation_profile: PreparationProfileRequest | None = None
    firm_templates: dict | None = None
    note_1: dict = Field(default_factory=dict)
    note_2: dict = Field(default_factory=dict)
    schedules: dict = Field(default_factory=dict)


class RollForwardRequest(BaseModel):
    tenant_id: UUID
    prior_engagement_id: UUID


class NoteReviewRequest(BaseModel):
    tenant_id: UUID
    comment: str | None = None


class ValidationOverrideRequest(BaseModel):
    tenant_id: UUID
    reason: str


class PriorEngagementCandidatesResponse(BaseModel):
    candidates: list[dict]


@router.get("/engagements/{engagement_id}/state")
def get_engagement_state(
    engagement_id: UUID,
    tenant_id: Annotated[UUID, Query()],
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> dict:
    require_same_tenant(current_user, tenant_id)
    require_engagement_participant(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    try:
        return _validated_state_response(
            build_engagement_state(session, tenant_id=tenant_id, engagement_id=engagement_id)
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


def _require_assigned_workflow_actor(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
    current_user: User,
    assignment_field: str,
    assignment_label: str,
) -> None:
    if current_user.role == UserRole.FIRM_ADMIN:
        return
    engagement = session.get(Engagement, engagement_id)
    if engagement is None or engagement.tenant_id != tenant_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Engagement not found.")
    assigned_user_id = getattr(engagement, assignment_field)
    if assigned_user_id is not None and assigned_user_id != current_user.user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Only the assigned {assignment_label} can perform this workflow action.",
        )


@router.post("/engagements/{engagement_id}/notes/{note_number}/submit-review")
def submit_note_for_review(
    engagement_id: UUID,
    note_number: int,
    payload: NoteReviewRequest,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> dict:
    require_same_tenant(current_user, payload.tenant_id)
    require_preparer_action(
        session,
        tenant_id=payload.tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    require_mutable_engagement(session, tenant_id=payload.tenant_id, engagement_id=engagement_id)
    try:
        return update_note_review_status(
            session,
            tenant_id=payload.tenant_id,
            engagement_id=engagement_id,
            note_number=note_number,
            actor_id=current_user.user_id,
            status_value="SUBMITTED",
            comment=payload.comment,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc


@router.post("/engagements/{engagement_id}/notes/{note_number}/approve")
def approve_note_review(
    engagement_id: UUID,
    note_number: int,
    payload: NoteReviewRequest,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> dict:
    require_same_tenant(current_user, payload.tenant_id)
    require_reviewer_action(
        session,
        tenant_id=payload.tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    require_mutable_engagement(session, tenant_id=payload.tenant_id, engagement_id=engagement_id)
    try:
        return update_note_review_status(
            session,
            tenant_id=payload.tenant_id,
            engagement_id=engagement_id,
            note_number=note_number,
            actor_id=current_user.user_id,
            status_value="APPROVED",
            comment=payload.comment,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc


@router.post("/engagements/{engagement_id}/notes/{note_number}/return")
def return_note_review(
    engagement_id: UUID,
    note_number: int,
    payload: NoteReviewRequest,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> dict:
    require_same_tenant(current_user, payload.tenant_id)
    require_reviewer_action(
        session,
        tenant_id=payload.tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    require_mutable_engagement(session, tenant_id=payload.tenant_id, engagement_id=engagement_id)
    try:
        return update_note_review_status(
            session,
            tenant_id=payload.tenant_id,
            engagement_id=engagement_id,
            note_number=note_number,
            actor_id=current_user.user_id,
            status_value="CHANGES_REQUESTED",
            comment=payload.comment,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc


@router.post(
    "/engagements/{engagement_id}/notes/{note_number}/sections/{section_key}/submit-review"
)
def submit_note_section_for_review(
    engagement_id: UUID,
    note_number: int,
    section_key: str,
    payload: NoteReviewRequest,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> dict:
    require_same_tenant(current_user, payload.tenant_id)
    require_preparer_action(
        session,
        tenant_id=payload.tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    require_mutable_engagement(session, tenant_id=payload.tenant_id, engagement_id=engagement_id)
    try:
        return update_note_review_status(
            session,
            tenant_id=payload.tenant_id,
            engagement_id=engagement_id,
            note_number=note_number,
            actor_id=current_user.user_id,
            status_value="SUBMITTED",
            comment=payload.comment,
            section_key=section_key,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc


@router.post("/engagements/{engagement_id}/notes/{note_number}/sections/{section_key}/approve")
def approve_note_section_review(
    engagement_id: UUID,
    note_number: int,
    section_key: str,
    payload: NoteReviewRequest,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> dict:
    require_same_tenant(current_user, payload.tenant_id)
    require_reviewer_action(
        session,
        tenant_id=payload.tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    require_mutable_engagement(session, tenant_id=payload.tenant_id, engagement_id=engagement_id)
    try:
        return update_note_review_status(
            session,
            tenant_id=payload.tenant_id,
            engagement_id=engagement_id,
            note_number=note_number,
            actor_id=current_user.user_id,
            status_value="APPROVED",
            comment=payload.comment,
            section_key=section_key,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc


@router.post("/engagements/{engagement_id}/notes/{note_number}/sections/{section_key}/return")
def return_note_section_review(
    engagement_id: UUID,
    note_number: int,
    section_key: str,
    payload: NoteReviewRequest,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> dict:
    require_same_tenant(current_user, payload.tenant_id)
    require_reviewer_action(
        session,
        tenant_id=payload.tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    require_mutable_engagement(session, tenant_id=payload.tenant_id, engagement_id=engagement_id)
    try:
        return update_note_review_status(
            session,
            tenant_id=payload.tenant_id,
            engagement_id=engagement_id,
            note_number=note_number,
            actor_id=current_user.user_id,
            status_value="CHANGES_REQUESTED",
            comment=payload.comment,
            section_key=section_key,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc


@router.post("/engagements/{engagement_id}/validations/{blocker_code}/override")
def override_validation(
    engagement_id: UUID,
    blocker_code: str,
    payload: ValidationOverrideRequest,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> dict:
    require_same_tenant(current_user, payload.tenant_id)
    require_reviewer_action(
        session,
        tenant_id=payload.tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    require_mutable_engagement(session, tenant_id=payload.tenant_id, engagement_id=engagement_id)
    try:
        return override_validation_blocker(
            session,
            tenant_id=payload.tenant_id,
            engagement_id=engagement_id,
            actor_id=current_user.user_id,
            blocker_code=blocker_code,
            reason=payload.reason,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc


@router.get(
    "/engagements/{engagement_id}/roll-forward/candidates",
    response_model=PriorEngagementCandidatesResponse,
)
def get_roll_forward_candidates(
    engagement_id: UUID,
    tenant_id: Annotated[UUID, Query()],
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> PriorEngagementCandidatesResponse:
    require_same_tenant(current_user, tenant_id)
    require_reviewer_action(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    try:
        return PriorEngagementCandidatesResponse(
            candidates=list_prior_engagement_candidates(
                session,
                tenant_id=tenant_id,
                engagement_id=engagement_id,
            )
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/engagements/{engagement_id}/roll-forward/preview")
def preview_roll_forward_state(
    engagement_id: UUID,
    payload: RollForwardRequest,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> dict:
    require_same_tenant(current_user, payload.tenant_id)
    require_reviewer_action(
        session,
        tenant_id=payload.tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    try:
        return preview_roll_forward(
            session,
            tenant_id=payload.tenant_id,
            engagement_id=engagement_id,
            prior_engagement_id=payload.prior_engagement_id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc


@router.post("/engagements/{engagement_id}/roll-forward")
def roll_forward_state(
    engagement_id: UUID,
    payload: RollForwardRequest,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> dict:
    require_same_tenant(current_user, payload.tenant_id)
    require_reviewer_action(
        session,
        tenant_id=payload.tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    try:
        return roll_forward_engagement(
            session,
            tenant_id=payload.tenant_id,
            engagement_id=engagement_id,
            prior_engagement_id=payload.prior_engagement_id,
            updated_by=current_user.user_id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc


@router.put("/engagements/{engagement_id}/state")
def update_engagement_state(
    engagement_id: UUID,
    payload: EngagementStateUpdateRequest,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> dict:
    require_same_tenant(current_user, payload.tenant_id)
    require_preparer_action(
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
        return _validated_state_response(
            upsert_engagement_state(
                session,
                tenant_id=payload.tenant_id,
                engagement_id=engagement_id,
                updated_by=current_user.user_id,
                comparative_source=payload.comparative_source,
                comparative_balances=(
                    payload.comparative_balances.model_dump()
                    if payload.comparative_balances is not None
                    else None
                ),
                rounding_basis=payload.rounding_basis,
                is_first_year=payload.is_first_year,
                is_msme=payload.is_msme,
                as18_as28_exempt=payload.as18_as28_exempt,
                as22_deferred_tax_exemption_availed=(
                    payload.as22_deferred_tax_exemption_availed
                ),
                cash_flow_included=payload.cash_flow_included,
                cash_flow_decline_reason=payload.cash_flow_decline_reason,
                cash_flow_statement=payload.cash_flow_statement,
                nce_format_confirmed=payload.nce_format_confirmed,
                msme_exemptions_availed=payload.msme_exemptions_availed,
                preparation_profile=(
                    payload.preparation_profile.model_dump(exclude_none=True)
                    if payload.preparation_profile is not None
                    else None
                ),
                firm_templates=payload.firm_templates,
                note_1=payload.note_1,
                note_2=payload.note_2,
                schedules=payload.schedules,
            )
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


def _validated_state_response(payload: dict) -> dict:
    try:
        return validate_engagement_state(payload)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Canonical engagement state failed internal schema validation.",
        ) from exc
