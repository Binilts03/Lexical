from datetime import date
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.auth import get_current_user, require_same_tenant
from app.api.workflow_auth import (
    require_engagement_participant,
    require_mutable_engagement,
    require_reviewer_action,
)
from app.persistence.models import Engagement, EngagementComplianceProfile, User
from app.persistence.session import get_session

router = APIRouter(prefix="/engine", tags=["compliance"])


class ComplianceProfileRequest(BaseModel):
    tenant_id: UUID
    entity_signatory_name: str | None = None
    entity_signatory_designation: str | None = None
    entity_signing_place: str | None = None
    entity_signing_date: date | None = None
    ca_name: str | None = None
    ca_membership_number: str | None = Field(default=None, pattern=r"^\d{6}$")
    firm_registration_number: str | None = None
    ca_signing_place: str | None = None
    ca_signing_date: date | None = None
    udin: str | None = Field(default=None, pattern=r"^[A-Z0-9]{18,20}$")
    msme_no_amounts_due: bool = False
    msme_principal_outstanding: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))
    msme_interest_outstanding: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))


class ComplianceProfileResponse(ComplianceProfileRequest):
    engagement_id: UUID
    updated_by: UUID


@router.put(
    "/engagements/{engagement_id}/compliance-profile",
    response_model=ComplianceProfileResponse,
)
def upsert_compliance_profile(
    engagement_id: UUID,
    payload: ComplianceProfileRequest,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> ComplianceProfileResponse:
    require_same_tenant(current_user, payload.tenant_id)
    require_reviewer_action(
        session,
        tenant_id=payload.tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    require_mutable_engagement(session, tenant_id=payload.tenant_id, engagement_id=engagement_id)
    profile = session.get(EngagementComplianceProfile, engagement_id)
    if profile is None:
        profile = EngagementComplianceProfile(
            engagement_id=engagement_id,
            tenant_id=payload.tenant_id,
            updated_by=current_user.user_id,
        )
        session.add(profile)
    _apply_payload(profile, payload=payload, updated_by=current_user.user_id)
    session.commit()
    session.refresh(profile)
    return _response(profile)


@router.get(
    "/engagements/{engagement_id}/compliance-profile",
    response_model=ComplianceProfileResponse,
)
def get_compliance_profile(
    engagement_id: UUID,
    tenant_id: UUID,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> ComplianceProfileResponse:
    require_same_tenant(current_user, tenant_id)
    require_engagement_participant(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    profile = session.get(EngagementComplianceProfile, engagement_id)
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Compliance profile not found.",
        )
    return _response(profile)


def _apply_payload(
    profile: EngagementComplianceProfile,
    *,
    payload: ComplianceProfileRequest,
    updated_by: UUID,
) -> None:
    profile.entity_signatory_name = _optional_text(payload.entity_signatory_name)
    profile.entity_signatory_designation = _optional_text(payload.entity_signatory_designation)
    profile.entity_signing_place = _optional_text(payload.entity_signing_place)
    profile.entity_signing_date = payload.entity_signing_date
    profile.ca_name = _optional_text(payload.ca_name)
    profile.ca_membership_number = _optional_text(payload.ca_membership_number)
    profile.firm_registration_number = _optional_text(payload.firm_registration_number)
    profile.ca_signing_place = _optional_text(payload.ca_signing_place)
    profile.ca_signing_date = payload.ca_signing_date
    profile.udin = _optional_text(payload.udin)
    profile.msme_no_amounts_due = payload.msme_no_amounts_due
    profile.msme_principal_outstanding = payload.msme_principal_outstanding
    profile.msme_interest_outstanding = payload.msme_interest_outstanding
    profile.updated_by = updated_by


def _response(profile: EngagementComplianceProfile) -> ComplianceProfileResponse:
    return ComplianceProfileResponse(
        engagement_id=profile.engagement_id,
        tenant_id=profile.tenant_id,
        entity_signatory_name=profile.entity_signatory_name,
        entity_signatory_designation=profile.entity_signatory_designation,
        entity_signing_place=profile.entity_signing_place,
        entity_signing_date=profile.entity_signing_date,
        ca_name=profile.ca_name,
        ca_membership_number=profile.ca_membership_number,
        firm_registration_number=profile.firm_registration_number,
        ca_signing_place=profile.ca_signing_place,
        ca_signing_date=profile.ca_signing_date,
        udin=profile.udin,
        msme_no_amounts_due=profile.msme_no_amounts_due,
        msme_principal_outstanding=profile.msme_principal_outstanding,
        msme_interest_outstanding=profile.msme_interest_outstanding,
        updated_by=profile.updated_by,
    )


def _require_engagement(session: Session, *, tenant_id: UUID, engagement_id: UUID) -> None:
    engagement = session.scalar(
        select(Engagement).where(
            Engagement.tenant_id == tenant_id,
            Engagement.engagement_id == engagement_id,
        )
    )
    if engagement is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Engagement not found.")


def _optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None
