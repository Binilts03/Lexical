import re
from datetime import UTC, date, datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import and_, func, or_, select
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
    ComparativeSourceVersion,
    ComparativeVersionStatus,
    Engagement,
    EngagementStatus,
    EngagementWorkflowEvent,
    RawIngestion,
    Tenant,
    User,
    UserRole,
)
from app.persistence.session import get_session

router = APIRouter(prefix="/engine", tags=["setup"])
MIN_SUPPORTED_PERIOD_START = date(2024, 4, 1)


def _validate_comparative_period(
    period_start: date | None,
    period_end: date | None,
    *,
    current_period_start: date,
) -> None:
    if (period_start is None) != (period_end is None):
        raise DomainValidationError("Comparative period start and end must be supplied together.")
    if period_start is None or period_end is None:
        return
    validate_reporting_period(period_start, period_end)
    if period_end >= current_period_start:
        raise DomainValidationError(
            "Comparative period must end before the current reporting period starts."
        )


class TenantCreateRequest(BaseModel):
    firm_name: str


class TenantResponse(BaseModel):
    tenant_id: UUID
    firm_name: str


class UserCreateRequest(BaseModel):
    # Public bootstrap has no authenticated tenant context yet.
    tenant_id: UUID | None = None
    email: str
    name: str
    role: UserRole
    password: str | None = Field(default=None, min_length=12, max_length=72)


class UserResponse(BaseModel):
    user_id: UUID
    tenant_id: UUID
    email: str
    name: str
    role: UserRole
    is_active: bool


class UserUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    role: UserRole | None = None
    is_active: bool | None = None


class EntityCreateRequest(BaseModel):
    name: str
    constitution: Constitution
    nature_of_business: str | None = None
    pan: str | None = Field(default=None, max_length=10)
    address: str | None = None


class EntityUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    constitution: Constitution | None = None
    nature_of_business: str | None = None
    pan: str | None = Field(default=None, max_length=10)
    address: str | None = None
    is_active: bool | None = None


class EntityResponse(BaseModel):
    entity_id: UUID
    tenant_id: UUID
    name: str
    constitution: Constitution
    nature_of_business: str | None
    pan: str | None
    address: str | None
    is_active: bool


class EngagementCreateRequest(BaseModel):
    entity_id: UUID
    period_start: date
    period_end: date
    comparative_period_start: date | None = None
    comparative_period_end: date | None = None
    created_by: UUID
    processor_id: UUID | None = None
    reviewer_id: UUID | None = None

    @model_validator(mode="before")
    @classmethod
    def reject_removed_statement_basis(cls, value):
        if isinstance(value, dict) and "statement_basis" in value:
            raise ValueError("statement_basis has been removed")
        return value


class EngagementUpdateRequest(BaseModel):
    period_start: date | None = None
    period_end: date | None = None
    comparative_period_start: date | None = None
    comparative_period_end: date | None = None
    is_active: bool | None = None

    @model_validator(mode="before")
    @classmethod
    def reject_removed_statement_basis(cls, value):
        if isinstance(value, dict) and "statement_basis" in value:
            raise ValueError("statement_basis has been removed")
        return value


class EngagementResponse(BaseModel):
    engagement_id: UUID
    tenant_id: UUID
    entity_id: UUID
    period_start: date
    period_end: date
    comparative_period_start: date | None = None
    comparative_period_end: date | None = None
    status: EngagementStatus
    created_by: UUID
    assigned_processor_id: UUID | None = None
    assigned_reviewer_id: UUID | None = None
    approved_by: UUID | None = None
    approved_at: datetime | None = None
    is_active: bool


class EngagementListItemResponse(EngagementResponse):
    entity_name: str
    constitution: str
    assigned_processor_name: str | None = None
    assigned_reviewer_name: str | None = None


class EngagementAssignmentRequest(BaseModel):
    processor_id: UUID | None = None
    reviewer_id: UUID | None = None
    comment: str | None = None


class EngagementCommentRequest(BaseModel):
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
    settings = get_settings()
    if not settings.public_signup_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Public signup is disabled.",
        )
    if not settings.local_or_test:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Use /auth/signup to create a firm account atomically.",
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
        tenant_id = resolve_tenant_id(current_user)
    else:
        if not get_settings().local_or_test:
            raise HTTPException(
                status_code=status.HTTP_410_GONE,
                detail="Use /auth/signup to create a firm account atomically.",
            )
        if payload.tenant_id is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="tenant_id is required for unauthenticated bootstrap signup.",
            )
        tenant_id = payload.tenant_id
    _require_tenant(session, tenant_id)
    existing_user = session.scalar(select(User).where(User.tenant_id == tenant_id).limit(1))
    if existing_user is not None:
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
    duplicate = session.scalar(select(User).where(User.email == email).limit(1))
    if duplicate is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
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
        is_active=user.is_active,
    )


@router.post("/entities", response_model=EntityResponse, status_code=status.HTTP_201_CREATED)
def create_entity(
    payload: EntityCreateRequest,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> EntityResponse:
    tenant_id = resolve_tenant_id(current_user)
    _require_tenant(session, tenant_id)
    require_role(current_user, {UserRole.FIRM_ADMIN})
    entity = ClientEntity(
        tenant_id=tenant_id,
        name=payload.name,
        constitution=payload.constitution,
        nature_of_business=payload.nature_of_business,
        pan=_normalise_pan(payload.pan),
        address=payload.address,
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
        pan=entity.pan,
        address=entity.address,
        is_active=entity.is_active,
    )


@router.get("/tenants/{tenant_id}/users", response_model=list[UserResponse])
def list_tenant_users(
    tenant_id: UUID,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
    role: UserRole | None = None,
    include_inactive: bool = False,
) -> list[UserResponse]:
    require_same_tenant(current_user, tenant_id)
    if include_inactive:
        require_role(current_user, {UserRole.FIRM_ADMIN})
    query = select(User).where(User.tenant_id == tenant_id)
    if not include_inactive:
        query = query.where(User.is_active.is_(True))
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
            is_active=user.is_active,
        )
        for user in users
    ]


@router.patch(
    "/tenants/{tenant_id}/users/{user_id}",
    response_model=UserResponse,
)
def update_tenant_user(
    tenant_id: UUID,
    user_id: UUID,
    payload: UserUpdateRequest,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> UserResponse:
    require_same_tenant(current_user, tenant_id)
    require_role(current_user, {UserRole.FIRM_ADMIN})
    if not payload.model_fields_set:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="At least one user field must be supplied.",
        )
    user = session.scalar(select(User).where(User.tenant_id == tenant_id, User.user_id == user_id))
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    next_role = payload.role or user.role
    next_active = payload.is_active if payload.is_active is not None else user.is_active
    if not next_active and user.user_id == current_user.user_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A firm admin cannot deactivate their own account.",
        )
    if user.role == UserRole.FIRM_ADMIN and (next_role != UserRole.FIRM_ADMIN or not next_active):
        other_admin = session.scalar(
            select(User).where(
                User.tenant_id == tenant_id,
                User.user_id != user.user_id,
                User.role == UserRole.FIRM_ADMIN,
                User.is_active.is_(True),
            )
        )
        if other_admin is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The tenant must retain at least one active firm admin.",
            )
    incompatible_assignment = session.scalar(
        select(Engagement).where(
            Engagement.tenant_id == tenant_id,
            Engagement.is_active.is_(True),
            or_(
                Engagement.assigned_processor_id == user.user_id,
                Engagement.assigned_reviewer_id == user.user_id,
            ),
        )
    )
    if incompatible_assignment is not None and (
        not next_active
        or (
            incompatible_assignment.assigned_processor_id == user.user_id
            and next_role not in {UserRole.FIRM_ADMIN, UserRole.PROCESSOR}
        )
        or (
            incompatible_assignment.assigned_reviewer_id == user.user_id
            and next_role != UserRole.REVIEWER
        )
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Reassign this user's active engagements before changing their role "
                "or deactivating them."
            ),
        )
    if payload.name is not None:
        user.name = payload.name.strip()
    if payload.role is not None:
        user.role = payload.role
    if payload.is_active is not None:
        user.is_active = payload.is_active
    session.commit()
    session.refresh(user)
    return _user_response(user)


@router.get("/entities", response_model=list[EntityResponse])
def list_entities(
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
    include_archived: bool = False,
) -> list[EntityResponse]:
    tenant_id = resolve_tenant_id(current_user)
    query = select(ClientEntity).where(ClientEntity.tenant_id == tenant_id)
    if current_user.role != UserRole.FIRM_ADMIN:
        query = query.where(
            ClientEntity.entity_id.in_(
                select(Engagement.entity_id).where(
                    Engagement.tenant_id == tenant_id,
                    engagement_participant_filter(current_user),
                )
            )
        )
    if not include_archived:
        query = query.where(ClientEntity.is_active.is_(True))
    entities = session.scalars(query.order_by(ClientEntity.name)).all()
    return [
        EntityResponse(
            entity_id=entity.entity_id,
            tenant_id=entity.tenant_id,
            name=entity.name,
            constitution=entity.constitution,
            nature_of_business=entity.nature_of_business,
            pan=entity.pan,
            address=entity.address,
            is_active=entity.is_active,
        )
        for entity in entities
    ]


@router.patch("/entities/{entity_id}", response_model=EntityResponse)
def update_entity(
    entity_id: UUID,
    payload: EntityUpdateRequest,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> EntityResponse:
    tenant_id = resolve_tenant_id(current_user)
    require_role(current_user, {UserRole.FIRM_ADMIN})
    if not payload.model_fields_set:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="At least one client field must be supplied.",
        )
    entity = session.scalar(
        select(ClientEntity).where(
            ClientEntity.tenant_id == tenant_id,
            ClientEntity.entity_id == entity_id,
        )
    )
    if entity is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client not found.")
    if payload.is_active is False:
        active_engagement = session.scalar(
            select(Engagement).where(
                Engagement.tenant_id == tenant_id,
                Engagement.entity_id == entity_id,
                Engagement.is_active.is_(True),
            )
        )
        if active_engagement is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Archive the client's active engagements before archiving the client.",
            )
    if payload.name is not None:
        entity.name = payload.name.strip()
    if payload.constitution is not None:
        entity.constitution = payload.constitution
    if "nature_of_business" in payload.model_fields_set:
        entity.nature_of_business = payload.nature_of_business or None
    if "pan" in payload.model_fields_set:
        entity.pan = _normalise_pan(payload.pan)
    if "address" in payload.model_fields_set:
        entity.address = payload.address or None
    if payload.is_active is not None:
        entity.is_active = payload.is_active
    session.commit()
    session.refresh(entity)
    return _entity_response(entity)


@router.get("/engagements", response_model=list[EngagementListItemResponse])
def list_engagements(
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
    include_archived: bool = False,
) -> list[EngagementListItemResponse]:
    tenant_id = resolve_tenant_id(current_user)
    participant_filter = engagement_participant_filter(current_user)
    processor = aliased(User)
    reviewer = aliased(User)
    query = (
        select(Engagement, ClientEntity, processor, reviewer)
        .outerjoin(
            ClientEntity,
            and_(
                ClientEntity.entity_id == Engagement.entity_id,
                ClientEntity.tenant_id == Engagement.tenant_id,
            ),
        )
        .outerjoin(
            processor,
            and_(
                processor.user_id == Engagement.assigned_processor_id,
                processor.tenant_id == Engagement.tenant_id,
            ),
        )
        .outerjoin(
            reviewer,
            and_(
                reviewer.user_id == Engagement.assigned_reviewer_id,
                reviewer.tenant_id == Engagement.tenant_id,
            ),
        )
        .where(Engagement.tenant_id == tenant_id, participant_filter)
    )
    if not include_archived:
        query = query.where(Engagement.is_active.is_(True))
    rows = session.execute(
        query.order_by(Engagement.period_end.desc(), Engagement.created_at.desc())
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
    tenant_id = resolve_tenant_id(current_user)
    _require_tenant(session, tenant_id)
    require_role(current_user, {UserRole.FIRM_ADMIN})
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
        _validate_comparative_period(
            payload.comparative_period_start,
            payload.comparative_period_end,
            current_period_start=payload.period_start,
        )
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
    if not entity.is_active:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An engagement cannot be created for an archived client.",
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
    processor_id = payload.processor_id or current_user.user_id
    _require_user_role(
        session,
        tenant_id=tenant_id,
        user_id=processor_id,
        roles={UserRole.FIRM_ADMIN, UserRole.PROCESSOR},
    )
    if payload.reviewer_id is not None:
        _require_user_role(
            session,
            tenant_id=tenant_id,
            user_id=payload.reviewer_id,
            role=UserRole.REVIEWER,
        )
    duplicate = session.scalar(
        select(Engagement).where(
            Engagement.tenant_id == tenant_id,
            Engagement.entity_id == payload.entity_id,
            Engagement.period_start == payload.period_start,
            Engagement.period_end == payload.period_end,
        )
    )
    if duplicate is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An engagement already exists for this client and reporting period.",
        )
    engagement = Engagement(
        tenant_id=tenant_id,
        entity_id=payload.entity_id,
        period_start=payload.period_start,
        period_end=payload.period_end,
        comparative_period_start=payload.comparative_period_start,
        comparative_period_end=payload.comparative_period_end,
        created_by=payload.created_by,
        assigned_processor_id=processor_id,
        assigned_reviewer_id=payload.reviewer_id,
    )
    session.add(engagement)
    session.flush()
    _record_workflow_event(
        session,
        engagement=engagement,
        actor_id=current_user.user_id,
        action="ASSIGNED",
        processor_id=processor_id,
        reviewer_id=payload.reviewer_id,
        comment="Initial engagement assignment.",
    )
    session.commit()
    session.refresh(engagement)
    return EngagementResponse(
        engagement_id=engagement.engagement_id,
        tenant_id=engagement.tenant_id,
        entity_id=engagement.entity_id,
        period_start=engagement.period_start,
        period_end=engagement.period_end,
        comparative_period_start=engagement.comparative_period_start,
        comparative_period_end=engagement.comparative_period_end,
        status=engagement.status,
        created_by=engagement.created_by,
        assigned_processor_id=engagement.assigned_processor_id,
        assigned_reviewer_id=engagement.assigned_reviewer_id,
        approved_by=engagement.approved_by,
        approved_at=engagement.approved_at,
        is_active=engagement.is_active,
    )


@router.patch("/engagements/{engagement_id}", response_model=EngagementResponse)
def update_engagement(
    engagement_id: UUID,
    payload: EngagementUpdateRequest,
    session: Annotated[Session, Depends(get_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> EngagementResponse:
    tenant_id = resolve_tenant_id(current_user)
    require_role(current_user, {UserRole.FIRM_ADMIN, UserRole.REVIEWER})
    if not payload.model_fields_set:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="At least one engagement field must be supplied.",
        )
    engagement = _scoped_engagement(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        include_inactive=True,
    )
    if current_user.role != UserRole.FIRM_ADMIN:
        require_engagement_participant(
            session,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            current_user=current_user,
        )
    metadata_fields = {
        "period_start",
        "period_end",
        "comparative_period_start",
        "comparative_period_end",
    }
    changes_metadata = bool(payload.model_fields_set & metadata_fields)
    archives = payload.is_active is False and engagement.is_active
    if payload.is_active is True and not engagement.is_active:
        entity = session.scalar(
            select(ClientEntity).where(
                ClientEntity.entity_id == engagement.entity_id,
                ClientEntity.tenant_id == tenant_id,
            )
        )
        if entity is None or not entity.is_active:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Restore the client before restoring its engagement.",
            )
    if (changes_metadata or archives) and engagement.status != EngagementStatus.DRAFT:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only draft engagements can be edited or archived.",
        )
    if changes_metadata:
        ingestion = session.scalar(
            select(RawIngestion).where(
                RawIngestion.engagement_id == engagement_id,
                RawIngestion.tenant_id == tenant_id,
            )
        )
        if ingestion is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=("Reporting period cannot change after source data has been imported."),
            )
        comparative_version = session.scalar(
            select(ComparativeSourceVersion.version_id).where(
                ComparativeSourceVersion.tenant_id == tenant_id,
                ComparativeSourceVersion.engagement_id == engagement_id,
                ComparativeSourceVersion.status != ComparativeVersionStatus.SUPERSEDED,
            )
        )
        if comparative_version is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "Reporting period cannot change after comparative figures "
                    "have been confirmed. Change the comparative source first."
                ),
            )
        period_start = payload.period_start or engagement.period_start
        period_end = payload.period_end or engagement.period_end
        if period_start < MIN_SUPPORTED_PERIOD_START:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Financial statement preparation is supported from FY 2024-25 onward.",
            )
        try:
            validate_reporting_period(period_start, period_end)
            if payload.model_fields_set & {
                "comparative_period_start",
                "comparative_period_end",
            }:
                if not {
                    "comparative_period_start",
                    "comparative_period_end",
                }.issubset(payload.model_fields_set):
                    raise DomainValidationError(
                        "Comparative period start and end must be supplied together."
                    )
                comparative_period_start = payload.comparative_period_start
                comparative_period_end = payload.comparative_period_end
            else:
                comparative_period_start = engagement.comparative_period_start
                comparative_period_end = engagement.comparative_period_end
            _validate_comparative_period(
                comparative_period_start,
                comparative_period_end,
                current_period_start=period_start,
            )
        except DomainValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc
        duplicate = session.scalar(
            select(Engagement).where(
                Engagement.tenant_id == tenant_id,
                Engagement.entity_id == engagement.entity_id,
                Engagement.period_start == period_start,
                Engagement.period_end == period_end,
                Engagement.engagement_id != engagement_id,
            )
        )
        if duplicate is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An engagement already exists for this client and reporting period.",
            )
        engagement.period_start = period_start
        engagement.period_end = period_end
        engagement.comparative_period_start = comparative_period_start
        engagement.comparative_period_end = comparative_period_end
    if payload.is_active is not None:
        engagement.is_active = payload.is_active
    action = "ARCHIVED" if archives else "RESTORED" if payload.is_active is True else "UPDATED"
    _record_workflow_event(
        session,
        engagement=engagement,
        actor_id=current_user.user_id,
        action=action,
    )
    session.commit()
    session.refresh(engagement)
    return _engagement_response(engagement)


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
    tenant_id = resolve_tenant_id(current_user)
    require_role(current_user, {UserRole.FIRM_ADMIN})
    engagement = _scoped_engagement(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
    )
    assignment_fields = payload.model_fields_set & {"processor_id", "reviewer_id"}
    if not assignment_fields:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="At least one processor or reviewer field must be supplied.",
        )
    if "processor_id" in assignment_fields and payload.processor_id is not None:
        _require_user_role(
            session,
            tenant_id=tenant_id,
            user_id=payload.processor_id,
            roles={UserRole.FIRM_ADMIN, UserRole.PROCESSOR},
        )
    if "processor_id" in assignment_fields:
        engagement.assigned_processor_id = payload.processor_id
    if "reviewer_id" in assignment_fields and payload.reviewer_id is not None:
        _require_user_role(
            session,
            tenant_id=tenant_id,
            user_id=payload.reviewer_id,
            role=UserRole.REVIEWER,
        )
    if "reviewer_id" in assignment_fields:
        engagement.assigned_reviewer_id = payload.reviewer_id
    _record_workflow_event(
        session,
        engagement=engagement,
        actor_id=current_user.user_id,
        action="ASSIGNED",
        processor_id=engagement.assigned_processor_id,
        reviewer_id=engagement.assigned_reviewer_id,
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
) -> EngagementResponse:
    tenant_id = resolve_tenant_id(current_user)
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
) -> EngagementResponse:
    tenant_id = resolve_tenant_id(current_user)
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
) -> EngagementResponse:
    tenant_id = resolve_tenant_id(current_user)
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
) -> EngagementResponse:
    """Reopen an EXPORTED engagement back to DRAFT.

    Exporting is terminal for the workflow state machine; reopening is the
    explicit escape hatch for corrections discovered after export. It clears
    the approval metadata so the engagement must go through review and
    approval again before it can be re-exported.
    """
    tenant_id = resolve_tenant_id(current_user)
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
    tenant_id = resolve_tenant_id(current_user)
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
) -> list[WorkflowEventResponse]:
    tenant_id = resolve_tenant_id(current_user)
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


def _scoped_engagement(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
    include_inactive: bool = False,
) -> Engagement:
    query = select(Engagement).where(
        Engagement.tenant_id == tenant_id,
        Engagement.engagement_id == engagement_id,
    )
    if not include_inactive:
        query = query.where(Engagement.is_active.is_(True))
    engagement = session.scalar(query)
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
        comparative_period_start=engagement.comparative_period_start,
        comparative_period_end=engagement.comparative_period_end,
        status=engagement.status,
        created_by=engagement.created_by,
        assigned_processor_id=engagement.assigned_processor_id,
        assigned_reviewer_id=engagement.assigned_reviewer_id,
        approved_by=engagement.approved_by,
        approved_at=engagement.approved_at,
        is_active=engagement.is_active,
    )


def _user_response(user: User) -> UserResponse:
    return UserResponse(
        user_id=user.user_id,
        tenant_id=user.tenant_id,
        email=user.email,
        name=user.name,
        role=user.role,
        is_active=user.is_active,
    )


def _entity_response(entity: ClientEntity) -> EntityResponse:
    return EntityResponse(
        entity_id=entity.entity_id,
        tenant_id=entity.tenant_id,
        name=entity.name,
        constitution=entity.constitution,
        nature_of_business=entity.nature_of_business,
        pan=entity.pan,
        address=entity.address,
        is_active=entity.is_active,
    )


def _normalise_pan(value: str | None) -> str | None:
    if value is None or not value.strip():
        return None
    pan = value.strip().upper()
    if re.fullmatch(r"[A-Z]{5}[0-9]{4}[A-Z]", pan) is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="PAN must use the format AAAAA9999A.",
        )
    return pan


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
