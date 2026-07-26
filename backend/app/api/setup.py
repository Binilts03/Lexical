from datetime import UTC, date, datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased

from app.api.auth import (
    get_current_user,
    get_optional_current_user,
    hash_password,
    require_role,
    require_same_tenant,
    resolve_tenant_id,
)
from app.api.workflow_auth import (
    engagement_participant_filter,
    require_engagement_participant,
    require_preparer_action,
    require_reviewer_action,
)
from app.application.engagement_state import build_engagement_state
from app.core.config import get_settings
from app.domain.engagement_setup import (
    Constitution,
    DomainValidationError,
    validate_reporting_period,
)
from app.persistence.models import (
    ClientEntity,
    Engagement,
    EngagementStatus,
    EngagementWorkflowEvent,
    StatementBasis,
    Tenant,
    User,
    UserRole,
)
from app.persistence.session import get_session

router = APIRouter(prefix="/engine", tags=["setup"])
MIN_SUPPORTED_PERIOD_START = date(2024, 4, 1)


class TenantCreateRequest(BaseModel):
    firm_name: str


class TenantResponse(BaseModel):
    tenant_id: UUID
    firm_name: str


class UserCreateRequest(BaseModel):
    # Deprecated compatibility shim: derived from the auth token when present;
    # only required for unauthenticated bootstrap signup.
    tenant_id: UUID | None = None
    email: str
    name: str
    role: UserRole
    password: str | None = Field(default=None, min_length=12)


class UserResponse(BaseModel):
    user_id: UUID
    tenant_id: UUID
    email: str
    name: str
    role: UserRole


class EntityCreateRequest(BaseModel):
    tenant_id: UUID | None = None  # deprecated shim; derived from the auth token
    name: str
    constitution: Constitution
    nature_of_business: str | None = None


class EntityResponse(BaseModel):
    entity_id: UUID
    tenant_id: UUID
    name: str
    constitution: Constitution
    nature_of_business: str | None


class EngagementCreateRequest(BaseModel):
    tenant_id: UUID | None = None  # deprecated shim; derived from the auth token
    entity_id: UUID
    period_start: date
    period_end: date
    created_by: UUID
    statement_basis: StatementBasis = StatementBasis.ACTUAL


class EngagementResponse(BaseModel):
    engagement_id: UUID
    tenant_id: UUID
    entity_id: UUID
    period_start: date
    period_end: date
    statement_basis: StatementBasis
    status: EngagementStatus
    created_by: UUID
    assigned_processor_id: UUID | None = None
    assigned_reviewer_id: UUID | None = None
    approved_by: UUID | None = None
    approved_at: datetime | None = None


class EngagementListItemResponse(EngagementResponse):
    entity_name: str
    constitution: str
    assigned_processor_name: str | None = None
    assigned_reviewer_name: str | None = None


class EngagementAssignmentRequest(BaseModel):
    tenant_id: UUID | None = None  # deprecated shim; derived from the auth token
    processor_id: UUID | None = None
    reviewer_id: UUID | None = None
    comment: str | None = None


class EngagementCommentRequest(BaseModel):
    tenant_id: UUID | None = None  # deprecated shim; derived from the auth token
    comment: str = Field(min_length=1, max_length=4000)


class WorkflowEventResponse(BaseModel):
    event_id: UUID
    engagement_id: UUID
    action: str
    actor_id: UUID
    processor_id: UUID | None = None
    reviewer_id: UUID | None = None
    comment: str | None = None
    created_at: datetime | None = None


@router.post("/tenants", response_model=TenantResponse, status_code=status.HTTP_201_CREATED)
def create_tenant(
    payload: TenantCreateRequest,
    session: Annotated[Session, Depends(get_session)],
) -> TenantResponse:
    if not get_settings().public_signup_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Public signup is disabled.",
        )
    tenant = Tenant(
        firm_name=payload.firm_name,
        subscription_ends_at=datetime.now(UTC) + timedelta(days=30),
    )
    session.add(tenant)
    session.commit()
    session.refresh(tenant)
    return TenantResponse(tenant_id=tenant.tenant_id, firm_name=tenant.firm_name)


@router.post("/users", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreateRequest,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User | None, Depends(get_optional_current_user)] = None,
) -> UserResponse:
    if current_user is not None:
        tenant_id = resolve_tenant_id(current_user, payload.tenant_id)
    else:
        if payload.tenant_id is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="tenant_id is required for unauthenticated bootstrap signup.",
            )
        tenant_id = payload.tenant_id
    _require_tenant(session, tenant_id)
    existing_active_user = session.scalar(
        select(User).where(User.tenant_id == tenant_id, User.is_active).limit(1)
    )
    if existing_active_user is not None:
        if current_user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication is required to create users for an existing tenant.",
            )
        if current_user.role != UserRole.FIRM_ADMIN:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only firm admins can create users.",
            )
    else:
        if not get_settings().public_signup_enabled:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Public signup is disabled.",
            )
        if payload.role != UserRole.FIRM_ADMIN:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="The first public signup user must be a firm admin.",
            )
        if payload.password is None and get_settings().app_env not in {
            "local",
            "development",
            "test",
        }:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Password is required for production user bootstrap.",
            )
    email = str(payload.email).lower()
    duplicate = session.scalar(
        select(User).where(User.tenant_id == tenant_id, User.email == email).limit(1)
    )
    if duplicate is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this email already exists for the tenant.",
        )
    user = User(
        tenant_id=tenant_id,
        email=email,
        name=payload.name,
        role=payload.role,
        password_hash=hash_password(payload.password) if payload.password else None,
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    return UserResponse(
        user_id=user.user_id,
        tenant_id=user.tenant_id,
        email=user.email,
        name=user.name,
        role=user.role,
    )


@router.post("/entities", response_model=EntityResponse, status_code=status.HTTP_201_CREATED)
def create_entity(
    payload: EntityCreateRequest,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> EntityResponse:
    tenant_id = resolve_tenant_id(current_user, payload.tenant_id)
    _require_tenant(session, tenant_id)
    require_role(current_user, {UserRole.FIRM_ADMIN, UserRole.REVIEWER})
    entity = ClientEntity(
        tenant_id=tenant_id,
        name=payload.name,
        constitution=payload.constitution,
        nature_of_business=payload.nature_of_business,
    )
    session.add(entity)
    session.commit()
    session.refresh(entity)
    return EntityResponse(
        entity_id=entity.entity_id,
        tenant_id=entity.tenant_id,
        name=entity.name,
        constitution=entity.constitution,
        nature_of_business=entity.nature_of_business,
    )


@router.get("/tenants/{tenant_id}/users", response_model=list[UserResponse])
def list_tenant_users(
    tenant_id: UUID,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
    role: UserRole | None = None,
) -> list[UserResponse]:
    require_same_tenant(current_user, tenant_id)
    query = select(User).where(User.tenant_id == tenant_id, User.is_active.is_(True))
    if role is not None:
        query = query.where(User.role == role)
    users = session.scalars(query.order_by(User.name, User.email)).all()
    return [
        UserResponse(
            user_id=user.user_id,
            tenant_id=user.tenant_id,
            email=user.email,
            name=user.name,
            role=user.role,
        )
        for user in users
    ]


@router.get("/entities", response_model=list[EntityResponse])
def list_entities(
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
    tenant_id: UUID | None = None,
) -> list[EntityResponse]:
    tenant_id = resolve_tenant_id(current_user, tenant_id)
    entities = session.scalars(
        select(ClientEntity)
        .where(ClientEntity.tenant_id == tenant_id, ClientEntity.is_active.is_(True))
        .order_by(ClientEntity.name)
    ).all()
    return [
        EntityResponse(
            entity_id=entity.entity_id,
            tenant_id=entity.tenant_id,
            name=entity.name,
            constitution=entity.constitution,
            nature_of_business=entity.nature_of_business,
        )
        for entity in entities
    ]


@router.get("/engagements", response_model=list[EngagementListItemResponse])
def list_engagements(
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
    tenant_id: UUID | None = None,
) -> list[EngagementListItemResponse]:
    tenant_id = resolve_tenant_id(current_user, tenant_id)
    participant_filter = engagement_participant_filter(current_user)
    processor = aliased(User)
    reviewer = aliased(User)
    rows = session.execute(
        select(Engagement, ClientEntity, processor, reviewer)
        .outerjoin(ClientEntity, ClientEntity.entity_id == Engagement.entity_id)
        .outerjoin(processor, processor.user_id == Engagement.assigned_processor_id)
        .outerjoin(reviewer, reviewer.user_id == Engagement.assigned_reviewer_id)
        .where(Engagement.tenant_id == tenant_id, participant_filter)
        .order_by(Engagement.period_end.desc(), Engagement.created_at.desc())
    ).all()
    return [
        EngagementListItemResponse(
            **_engagement_response(engagement).model_dump(),
            entity_name=entity.name if entity is not None else "",
            constitution=entity.constitution if entity is not None else "",
            assigned_processor_name=proc.name if proc is not None else None,
            assigned_reviewer_name=rev.name if rev is not None else None,
        )
        for engagement, entity, proc, rev in rows
    ]


@router.post("/engagements", response_model=EngagementResponse, status_code=status.HTTP_201_CREATED)
def create_engagement(
    payload: EngagementCreateRequest,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> EngagementResponse:
    tenant_id = resolve_tenant_id(current_user, payload.tenant_id)
    _require_tenant(session, tenant_id)
    require_role(current_user, {UserRole.FIRM_ADMIN, UserRole.REVIEWER})
    if current_user.user_id != payload.created_by:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Authenticated user must match created_by.",
        )
    if payload.period_start < MIN_SUPPORTED_PERIOD_START:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Financial statement preparation is supported from FY 2024-25 onward.",
        )
    try:
        validate_reporting_period(payload.period_start, payload.period_end)
    except DomainValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    entity = session.scalar(
        select(ClientEntity).where(
            ClientEntity.entity_id == payload.entity_id,
            ClientEntity.tenant_id == tenant_id,
        )
    )
    if entity is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Entity does not belong to tenant.",
        )
    user = session.scalar(
        select(User).where(
            User.user_id == payload.created_by,
            User.tenant_id == tenant_id,
        )
    )
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="User does not belong to tenant.",
        )
    engagement = Engagement(
        tenant_id=tenant_id,
        entity_id=payload.entity_id,
        period_start=payload.period_start,
        period_end=payload.period_end,
        statement_basis=payload.statement_basis,
        created_by=payload.created_by,
    )
    session.add(engagement)
    session.commit()
    session.refresh(engagement)
    return EngagementResponse(
        engagement_id=engagement.engagement_id,
        tenant_id=engagement.tenant_id,
        entity_id=engagement.entity_id,
        period_start=engagement.period_start,
        period_end=engagement.period_end,
        statement_basis=engagement.statement_basis,
        status=engagement.status,
        created_by=engagement.created_by,
        assigned_processor_id=engagement.assigned_processor_id,
        assigned_reviewer_id=engagement.assigned_reviewer_id,
        approved_by=engagement.approved_by,
        approved_at=engagement.approved_at,
    )


@router.post(
    "/engagements/{engagement_id}/assign",
    response_model=EngagementResponse,
)
def assign_engagement_users(
    engagement_id: UUID,
    payload: EngagementAssignmentRequest,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> EngagementResponse:
    tenant_id = resolve_tenant_id(current_user, payload.tenant_id)
    require_role(current_user, {UserRole.FIRM_ADMIN})
    engagement = _scoped_engagement(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )
    if payload.processor_id is None and payload.reviewer_id is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="At least one processor or reviewer must be assigned.",
        )
    if payload.processor_id is not None:
        _require_user_role(
            session,
            tenant_id=tenant_id,
            user_id=payload.processor_id,
            roles={UserRole.FIRM_ADMIN, UserRole.PROCESSOR},
        )
        engagement.assigned_processor_id = payload.processor_id
    if payload.reviewer_id is not None:
        _require_user_role(
            session,
            tenant_id=tenant_id,
            user_id=payload.reviewer_id,
            role=UserRole.REVIEWER,
        )
        engagement.assigned_reviewer_id = payload.reviewer_id
    _record_workflow_event(
        session,
        engagement=engagement,
        actor_id=current_user.user_id,
        action="ASSIGNED",
        processor_id=payload.processor_id,
        reviewer_id=payload.reviewer_id,
        comment=payload.comment,
    )
    session.commit()
    session.refresh(engagement)
    return _engagement_response(engagement)


@router.post(
    "/engagements/{engagement_id}/submit-review",
    response_model=EngagementResponse,
)
def submit_engagement_for_review(
    engagement_id: UUID,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
    tenant_id: UUID | None = None,
) -> EngagementResponse:
    tenant_id = resolve_tenant_id(current_user, tenant_id)
    engagement = require_preparer_action(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    if engagement.status != EngagementStatus.DRAFT:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only draft engagements can be submitted for review.",
        )
    canonical_state = build_engagement_state(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )
    blocker_codes = [
        blocker["code"]
        for blocker in canonical_state["validations"]["hard_blockers"]
        if blocker.get("severity") == "ERROR"
    ]
    if blocker_codes:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                "Draft cannot be submitted until validation blockers are resolved"
                f": {', '.join(blocker_codes[:10])}."
            ),
        )
    engagement.status = EngagementStatus.IN_REVIEW
    engagement.approved_by = None
    engagement.approved_at = None
    _record_workflow_event(
        session,
        engagement=engagement,
        actor_id=current_user.user_id,
        action="SUBMITTED_FOR_REVIEW",
    )
    session.commit()
    session.refresh(engagement)
    return _engagement_response(engagement)


@router.post(
    "/engagements/{engagement_id}/approve",
    response_model=EngagementResponse,
)
def approve_engagement(
    engagement_id: UUID,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
    tenant_id: UUID | None = None,
) -> EngagementResponse:
    tenant_id = resolve_tenant_id(current_user, tenant_id)
    engagement = require_reviewer_action(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    if engagement.status != EngagementStatus.IN_REVIEW:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only engagements in review can be approved.",
        )
    canonical_state = build_engagement_state(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )
    unresolved_blockers = [
        blocker["code"]
        for blocker in canonical_state["validations"]["hard_blockers"]
        if blocker.get("severity") == "ERROR"
    ]
    if unresolved_blockers:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                "Engagement cannot be approved until validation blockers are resolved"
                f": {', '.join(unresolved_blockers[:10])}."
            ),
        )
    engagement.status = EngagementStatus.APPROVED
    engagement.approved_by = current_user.user_id
    engagement.approved_at = datetime.now(UTC)
    _record_workflow_event(
        session,
        engagement=engagement,
        actor_id=current_user.user_id,
        action="APPROVED",
    )
    session.commit()
    session.refresh(engagement)
    return _engagement_response(engagement)


@router.post(
    "/engagements/{engagement_id}/return-to-draft",
    response_model=EngagementResponse,
)
def return_engagement_to_draft(
    engagement_id: UUID,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
    tenant_id: UUID | None = None,
) -> EngagementResponse:
    tenant_id = resolve_tenant_id(current_user, tenant_id)
    engagement = require_reviewer_action(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    if engagement.status not in {EngagementStatus.IN_REVIEW, EngagementStatus.APPROVED}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only in-review or approved engagements can be returned to draft.",
        )
    engagement.status = EngagementStatus.DRAFT
    engagement.approved_by = None
    engagement.approved_at = None
    _record_workflow_event(
        session,
        engagement=engagement,
        actor_id=current_user.user_id,
        action="RETURNED_TO_DRAFT",
    )
    session.commit()
    session.refresh(engagement)
    return _engagement_response(engagement)


@router.post(
    "/engagements/{engagement_id}/reopen",
    response_model=EngagementResponse,
)
def reopen_engagement(
    engagement_id: UUID,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
    tenant_id: UUID | None = None,
) -> EngagementResponse:
    """Reopen an EXPORTED engagement back to DRAFT (reviewer-gated).

    Exporting is terminal for the workflow state machine; reopening is the
    explicit escape hatch for corrections discovered after export. It clears
    the approval metadata so the engagement must go through review and
    approval again before it can be re-exported.
    """
    tenant_id = resolve_tenant_id(current_user, tenant_id)
    engagement = require_reviewer_action(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    if engagement.status != EngagementStatus.EXPORTED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only exported engagements can be reopened.",
        )
    engagement.status = EngagementStatus.DRAFT
    engagement.approved_by = None
    engagement.approved_at = None
    _record_workflow_event(
        session,
        engagement=engagement,
        actor_id=current_user.user_id,
        action="REOPENED",
    )
    session.commit()
    session.refresh(engagement)
    return _engagement_response(engagement)


@router.post(
    "/engagements/{engagement_id}/comments",
    response_model=WorkflowEventResponse,
)
def add_engagement_comment(
    engagement_id: UUID,
    payload: EngagementCommentRequest,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> WorkflowEventResponse:
    tenant_id = resolve_tenant_id(current_user, payload.tenant_id)
    engagement = require_engagement_participant(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    event = _record_workflow_event(
        session,
        engagement=engagement,
        actor_id=current_user.user_id,
        action="COMMENTED",
        comment=payload.comment,
    )
    session.commit()
    session.refresh(event)
    return _workflow_event_response(event)


@router.get(
    "/engagements/{engagement_id}/workflow",
    response_model=list[WorkflowEventResponse],
)
def list_engagement_workflow(
    engagement_id: UUID,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
    tenant_id: UUID | None = None,
) -> list[WorkflowEventResponse]:
    tenant_id = resolve_tenant_id(current_user, tenant_id)
    require_engagement_participant(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        current_user=current_user,
    )
    events = session.scalars(
        select(EngagementWorkflowEvent)
        .where(
            EngagementWorkflowEvent.tenant_id == tenant_id,
            EngagementWorkflowEvent.engagement_id == engagement_id,
        )
        .order_by(EngagementWorkflowEvent.created_at, EngagementWorkflowEvent.event_id)
    )
    return [_workflow_event_response(event) for event in events]


def _require_tenant(session: Session, tenant_id: UUID) -> None:
    if session.get(Tenant, tenant_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found.")


def _scoped_engagement(session: Session, *, tenant_id: UUID, engagement_id: UUID) -> Engagement:
    engagement = session.scalar(
        select(Engagement).where(
            Engagement.tenant_id == tenant_id,
            Engagement.engagement_id == engagement_id,
        )
    )
    if engagement is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Engagement not found.")
    return engagement


def _require_user_role(
    session: Session,
    *,
    tenant_id: UUID,
    user_id: UUID,
    role: UserRole | None = None,
    roles: set[UserRole] | None = None,
) -> User:
    allowed_roles = roles or ({role} if role is not None else set())
    user = session.scalar(
        select(User).where(
            User.tenant_id == tenant_id,
            User.user_id == user_id,
            User.role.in_(allowed_roles),
            User.is_active.is_(True),
        )
    )
    if user is None:
        role_names = ", ".join(sorted(role.value for role in allowed_roles))
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Assigned user must have an active allowed role: {role_names}.",
        )
    return user


def _record_workflow_event(
    session: Session,
    *,
    engagement: Engagement,
    actor_id: UUID,
    action: str,
    processor_id: UUID | None = None,
    reviewer_id: UUID | None = None,
    comment: str | None = None,
) -> EngagementWorkflowEvent:
    created_at = datetime.now(UTC)
    latest_created_at = session.scalar(
        select(func.max(EngagementWorkflowEvent.created_at)).where(
            EngagementWorkflowEvent.tenant_id == engagement.tenant_id,
            EngagementWorkflowEvent.engagement_id == engagement.engagement_id,
        )
    )
    if latest_created_at is not None:
        if latest_created_at.tzinfo is None:
            latest_created_at = latest_created_at.replace(tzinfo=UTC)
        if created_at <= latest_created_at:
            created_at = latest_created_at + timedelta(microseconds=1)
    event = EngagementWorkflowEvent(
        tenant_id=engagement.tenant_id,
        engagement_id=engagement.engagement_id,
        action=action,
        actor_id=actor_id,
        processor_id=processor_id,
        reviewer_id=reviewer_id,
        comment=comment,
        created_at=created_at,
    )
    session.add(event)
    return event


def _engagement_response(engagement: Engagement) -> EngagementResponse:
    return EngagementResponse(
        engagement_id=engagement.engagement_id,
        tenant_id=engagement.tenant_id,
        entity_id=engagement.entity_id,
        period_start=engagement.period_start,
        period_end=engagement.period_end,
        statement_basis=engagement.statement_basis,
        status=engagement.status,
        created_by=engagement.created_by,
        assigned_processor_id=engagement.assigned_processor_id,
        assigned_reviewer_id=engagement.assigned_reviewer_id,
        approved_by=engagement.approved_by,
        approved_at=engagement.approved_at,
    )


def _workflow_event_response(event: EngagementWorkflowEvent) -> WorkflowEventResponse:
    return WorkflowEventResponse(
        event_id=event.event_id,
        engagement_id=event.engagement_id,
        action=event.action,
        actor_id=event.actor_id,
        processor_id=event.processor_id,
        reviewer_id=event.reviewer_id,
        comment=event.comment,
        created_at=event.created_at,
    )
