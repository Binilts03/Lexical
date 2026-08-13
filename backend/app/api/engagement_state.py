from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.auth import get_current_user, resolve_tenant_id
from app.api.errors import http_error_for
from app.api.workflow_auth import (
    require_engagement_participant,
    require_mutable_engagement,
    require_preparer_action,
    require_reviewer_action,
)
from app.application.engagement_state import (
    build_engagement_state,
    override_validation_blocker,
    submit_ready_notes,
    update_note_review_status,
    upsert_engagement_state,
)
from app.application.roll_forward import (
    list_prior_engagement_candidates,
    preview_roll_forward,
    roll_forward_engagement,
)
from app.domain.exceptions import DomainError
from app.domain.schema_registry import validate_engagement_state
from app.persistence.models import EngagementStateRecord, EngagementWorkflowEvent, User
from app.persistence.session import get_session

router = APIRouter(prefix="/engine", tags=["engagement-state"])


class PreparationOwnershipProfileRequest(BaseModel):
    model: Literal["PROPRIETOR", "PARTNERS", "KARTA", "TRUSTEES", "MEMBERS", "OWNERS"] | None = None
    has_current_accounts: bool | None = None


class PreparationOperationsProfileRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sells_goods: bool | None = None
    provides_services: bool | None = None
    has_inventory: bool | None = None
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


class MsmeCriteriaRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    securities_not_listed: bool
    not_bank_fi_insurance: bool
    turnover_crore: float = Field(ge=0)
    borrowings_crore: float = Field(ge=0)
    not_holding_subsidiary_of_non_msme: bool


class SourceConfirmationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    balances_finalised: bool
    reconciliation_reference: str = Field(default="", max_length=255)


class EngagementStateUpdateRequest(BaseModel):
    comparative_source: str | None = None
    comparative_balances: ComparativeBalancesRequest | None = None
    rounding_basis: str | None = None
    is_first_year: bool | None = None
    msme_criteria: MsmeCriteriaRequest | None = None
    as22_deferred_tax_exemption_availed: bool | None = None
    cash_flow_included: bool | None = None
    cash_flow_decline_reason: str | None = None
    cash_flow_statement: dict | None = None
    nce_format_confirmed: bool | None = None
    msme_exemptions_availed: list[str] | None = None
    preparation_profile: PreparationProfileRequest | None = None
    firm_templates: dict | None = None
    source_confirmation: SourceConfirmationRequest | None = None
    note_1: dict = Field(default_factory=dict)
    note_2: dict = Field(default_factory=dict)
    schedules: dict = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def reject_removed_basis_details(cls, value):
        if isinstance(value, dict) and "basis_details" in value:
            raise ValueError("basis_details has been removed")
        return value


class RollForwardRequest(BaseModel):
    prior_engagement_id: UUID


class NoteReviewRequest(BaseModel):
    comment: str | None = None


class ValidationOverrideRequest(BaseModel):
    reason: str


class PriorEngagementCandidatesResponse(BaseModel):
    candidates: list[dict]


@router.get("/engagements/{engagement_id}/state")
def get_engagement_state(
    engagement_id: UUID,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> dict:
    tenant_id = resolve_tenant_id(current_user)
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
    except DomainError as exc:
        raise http_error_for(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/engagements/{engagement_id}/notes/{note_number}/submit-review")
def submit_note_for_review(
    engagement_id: UUID,
    note_number: int,
    payload: NoteReviewRequest,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> dict:
    tenant_id = resolve_tenant_id(current_user)
    require_preparer_action(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    require_mutable_engagement(session, tenant_id=tenant_id, engagement_id=engagement_id)
    try:
        return update_note_review_status(
            session,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            note_number=note_number,
            actor_id=current_user.user_id,
            status_value="SUBMITTED",
            comment=payload.comment,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc


@router.post("/engagements/{engagement_id}/notes/submit-ready")
def submit_all_ready_notes(
    engagement_id: UUID,
    payload: NoteReviewRequest,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> dict:
    tenant_id = resolve_tenant_id(current_user)
    require_preparer_action(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    require_mutable_engagement(session, tenant_id=tenant_id, engagement_id=engagement_id)
    try:
        return submit_ready_notes(
            session,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            actor_id=current_user.user_id,
            comment=payload.comment,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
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
    tenant_id = resolve_tenant_id(current_user)
    require_reviewer_action(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    require_mutable_engagement(session, tenant_id=tenant_id, engagement_id=engagement_id)
    try:
        return update_note_review_status(
            session,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            note_number=note_number,
            actor_id=current_user.user_id,
            status_value="APPROVED",
            comment=payload.comment,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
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
    tenant_id = resolve_tenant_id(current_user)
    require_reviewer_action(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    require_mutable_engagement(session, tenant_id=tenant_id, engagement_id=engagement_id)
    try:
        return update_note_review_status(
            session,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            note_number=note_number,
            actor_id=current_user.user_id,
            status_value="CHANGES_REQUESTED",
            comment=payload.comment,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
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
    tenant_id = resolve_tenant_id(current_user)
    require_preparer_action(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    require_mutable_engagement(session, tenant_id=tenant_id, engagement_id=engagement_id)
    try:
        return update_note_review_status(
            session,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            note_number=note_number,
            actor_id=current_user.user_id,
            status_value="SUBMITTED",
            comment=payload.comment,
            section_key=section_key,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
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
    tenant_id = resolve_tenant_id(current_user)
    require_reviewer_action(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    require_mutable_engagement(session, tenant_id=tenant_id, engagement_id=engagement_id)
    try:
        return update_note_review_status(
            session,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            note_number=note_number,
            actor_id=current_user.user_id,
            status_value="APPROVED",
            comment=payload.comment,
            section_key=section_key,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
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
    tenant_id = resolve_tenant_id(current_user)
    require_reviewer_action(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    require_mutable_engagement(session, tenant_id=tenant_id, engagement_id=engagement_id)
    try:
        return update_note_review_status(
            session,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            note_number=note_number,
            actor_id=current_user.user_id,
            status_value="CHANGES_REQUESTED",
            comment=payload.comment,
            section_key=section_key,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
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
    tenant_id = resolve_tenant_id(current_user)
    require_reviewer_action(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    require_mutable_engagement(session, tenant_id=tenant_id, engagement_id=engagement_id)
    try:
        return override_validation_blocker(
            session,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            actor_id=current_user.user_id,
            blocker_code=blocker_code,
            reason=payload.reason,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc


@router.get(
    "/engagements/{engagement_id}/roll-forward/candidates",
    response_model=PriorEngagementCandidatesResponse,
)
def get_roll_forward_candidates(
    engagement_id: UUID,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> PriorEngagementCandidatesResponse:
    tenant_id = resolve_tenant_id(current_user)
    require_engagement_participant(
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
    except DomainError as exc:
        raise http_error_for(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/engagements/{engagement_id}/roll-forward/preview")
def preview_roll_forward_state(
    engagement_id: UUID,
    payload: RollForwardRequest,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> dict:
    tenant_id = resolve_tenant_id(current_user)
    require_engagement_participant(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    try:
        return preview_roll_forward(
            session,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            prior_engagement_id=payload.prior_engagement_id,
        )
    except DomainError as exc:
        raise http_error_for(exc) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc


@router.post("/engagements/{engagement_id}/roll-forward")
def roll_forward_state(
    engagement_id: UUID,
    payload: RollForwardRequest,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> dict:
    tenant_id = resolve_tenant_id(current_user)
    require_preparer_action(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    require_mutable_engagement(session, tenant_id=tenant_id, engagement_id=engagement_id)
    try:
        return roll_forward_engagement(
            session,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            prior_engagement_id=payload.prior_engagement_id,
            updated_by=current_user.user_id,
        )
    except DomainError as exc:
        raise http_error_for(exc) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc


@router.put("/engagements/{engagement_id}/state")
def update_engagement_state(
    engagement_id: UUID,
    payload: EngagementStateUpdateRequest,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> dict:
    tenant_id = resolve_tenant_id(current_user)
    comparative_fields = {"comparative_source", "comparative_balances", "is_first_year"}
    comparative_only = (
        bool(payload.model_fields_set) and payload.model_fields_set <= comparative_fields
    )
    state_record = session.scalar(
        select(EngagementStateRecord).where(
            EngagementStateRecord.tenant_id == tenant_id,
            EngagementStateRecord.engagement_id == engagement_id,
        )
    )
    stored_balances = (
        (state_record.notes_json or {}).get("comparative_balances", {}) if state_record else {}
    )
    amends_comparatives = comparative_only and any(
        isinstance(stored_balances.get(section), dict) and stored_balances[section]
        for section in ("by_ledger_id", "by_ledger_name")
    )
    guard = require_reviewer_action if amends_comparatives else require_preparer_action
    guard(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    require_mutable_engagement(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )
    try:
        result = upsert_engagement_state(
            session,
            tenant_id=tenant_id,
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
            msme_criteria=(
                payload.msme_criteria.model_dump() if payload.msme_criteria is not None else None
            ),
            as22_deferred_tax_exemption_availed=(payload.as22_deferred_tax_exemption_availed),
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
            source_confirmation=(
                payload.source_confirmation.model_dump()
                if payload.source_confirmation is not None
                else None
            ),
            note_1=payload.note_1,
            note_2=payload.note_2,
            schedules=payload.schedules,
        )
        if amends_comparatives:
            session.add(
                EngagementWorkflowEvent(
                    tenant_id=tenant_id,
                    engagement_id=engagement_id,
                    action="COMPARATIVE_AMENDED",
                    actor_id=current_user.user_id,
                )
            )
            session.commit()
            result = build_engagement_state(
                session,
                tenant_id=tenant_id,
                engagement_id=engagement_id,
            )
        return _validated_state_response(result)
    except DomainError as exc:
        raise http_error_for(exc) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc


def _validated_state_response(payload: dict) -> dict:
    try:
        return validate_engagement_state(payload)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Canonical engagement state failed internal schema validation.",
        ) from exc
