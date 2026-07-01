from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.persistence.models import Engagement, EngagementStatus, User, UserRole

MUTABLE_ENGAGEMENT_STATUSES = {
    EngagementStatus.DRAFT,
    EngagementStatus.IN_REVIEW,
}


def scoped_engagement(session: Session, *, tenant_id: UUID, engagement_id: UUID) -> Engagement:
    engagement = session.scalar(
        select(Engagement).where(
            Engagement.tenant_id == tenant_id,
            Engagement.engagement_id == engagement_id,
        )
    )
    if engagement is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Engagement not found.")
    return engagement


def require_mutable_engagement(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
) -> Engagement:
    engagement = scoped_engagement(session, tenant_id=tenant_id, engagement_id=engagement_id)
    if engagement.status not in MUTABLE_ENGAGEMENT_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Engagement is approved or exported. Reopen it explicitly before changing "
                "source data, schedules, classifications, or compliance state."
            ),
        )
    return engagement


def require_preparer_action(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
    current_user: User,
) -> Engagement:
    engagement = scoped_engagement(session, tenant_id=tenant_id, engagement_id=engagement_id)
    if current_user.role == UserRole.FIRM_ADMIN:
        return engagement
    if current_user.role != UserRole.PROCESSOR:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Action requires a firm admin or processor.",
        )
    if (
        engagement.assigned_processor_id is not None
        and engagement.assigned_processor_id != current_user.user_id
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the assigned processor can perform this action.",
        )
    return engagement


def require_reviewer_action(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
    current_user: User,
) -> Engagement:
    engagement = scoped_engagement(session, tenant_id=tenant_id, engagement_id=engagement_id)
    if current_user.role == UserRole.FIRM_ADMIN:
        return engagement
    if current_user.role != UserRole.REVIEWER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Action requires a firm admin or reviewer.",
        )
    if (
        engagement.assigned_reviewer_id is not None
        and engagement.assigned_reviewer_id != current_user.user_id
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the assigned reviewer can perform this action.",
        )
    return engagement


def require_engagement_participant(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
    current_user: User,
) -> Engagement:
    engagement = scoped_engagement(session, tenant_id=tenant_id, engagement_id=engagement_id)
    if current_user.role == UserRole.FIRM_ADMIN:
        return engagement
    if current_user.user_id in {
        engagement.assigned_processor_id,
        engagement.assigned_reviewer_id,
    }:
        return engagement
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Only assigned engagement participants can access this engagement.",
    )


def engagement_participant_filter(user: User):
    if user.role == UserRole.FIRM_ADMIN:
        return True
    return (
        (Engagement.assigned_processor_id == user.user_id)
        | (Engagement.assigned_reviewer_id == user.user_id)
    )
