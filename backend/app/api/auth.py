import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Response, status
from jose import JWTError, jwt
from passlib.context import CryptContext
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.persistence.models import RefreshTokenSession, Tenant, User, UserRole
from app.persistence.session import get_session

router = APIRouter(prefix="/auth", tags=["auth"])
password_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
ALGORITHM = "HS256"
TokenKind = Literal["access", "refresh"]
REFRESH_COOKIE_NAME = "nce.refresh_token"
CSRF_COOKIE_NAME = "nce.csrf_token"
CSRF_HEADER_NAME = "X-CSRF-Token"


class LoginRequest(BaseModel):
    email: str = Field(min_length=1, max_length=320)
    password: str = Field(min_length=1, max_length=72)


class SignupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    firm_name: str = Field(min_length=1, max_length=255)
    admin_name: str = Field(min_length=1, max_length=255)
    email: str = Field(min_length=1, max_length=320)
    password: str = Field(min_length=12, max_length=72)


class RefreshRequest(BaseModel):
    pass


class LogoutRequest(BaseModel):
    pass


class TokenResponse(BaseModel):
    access_token: str
    csrf_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int


class CurrentUserResponse(BaseModel):
    user_id: UUID
    tenant_id: UUID
    firm_name: str
    email: str
    name: str
    role: UserRole


def hash_password(password: str) -> str:
    return str(password_context.hash(password))


def verify_password(password: str, password_hash: str) -> bool:
    return bool(password_context.verify(password, password_hash))


def create_access_token(user: User) -> str:
    settings = get_settings()
    return _create_token(
        user,
        token_kind="access",
        expires_delta=timedelta(minutes=settings.access_token_expire_minutes),
    )


def create_refresh_token(user: User) -> str:
    settings = get_settings()
    return _create_token(
        user,
        token_kind="refresh",
        expires_delta=timedelta(days=settings.refresh_token_expire_days),
    )


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    response: Response,
    session: Annotated[Session, Depends(get_session)],
) -> TokenResponse:
    users = session.scalars(
        select(User).where(User.email == payload.email.strip().lower()).limit(2)
    ).all()
    if len(users) != 1:
        raise _invalid_credentials()
    user = users[0]
    if not user.is_active or user.password_hash is None:
        raise _invalid_credentials()
    if not verify_password(payload.password, user.password_hash):
        raise _invalid_credentials()
    return _token_response(session, user, response=response)


@router.post("/signup", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def signup(
    payload: SignupRequest,
    response: Response,
    session: Annotated[Session, Depends(get_session)],
) -> TokenResponse:
    settings = get_settings()
    if not settings.public_signup_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Public signup is disabled.",
        )
    firm_name = payload.firm_name.strip()
    admin_name = payload.admin_name.strip()
    email = payload.email.strip().lower()
    if not firm_name or not admin_name or not email:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Firm name, administrator name, and email are required.",
        )
    if session.scalar(select(User.user_id).where(User.email == email).limit(1)) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )
    try:
        tenant = Tenant(
            firm_name=firm_name,
            subscription_ends_at=datetime.now(UTC) + timedelta(days=30),
        )
        session.add(tenant)
        session.flush()
        user = User(
            tenant_id=tenant.tenant_id,
            email=email,
            name=admin_name,
            role=UserRole.FIRM_ADMIN,
            password_hash=hash_password(payload.password),
        )
        session.add(user)
        session.flush()
        return _token_response(session, user, response=response)
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Unable to create this account because its identity is already in use.",
        ) from exc


@router.post("/refresh", response_model=TokenResponse)
def refresh(
    payload: RefreshRequest,
    response: Response,
    session: Annotated[Session, Depends(get_session)],
    refresh_token: Annotated[str | None, Cookie(alias=REFRESH_COOKIE_NAME)] = None,
    csrf_cookie: Annotated[str | None, Cookie(alias=CSRF_COOKIE_NAME)] = None,
    csrf_header: Annotated[str | None, Header(alias=CSRF_HEADER_NAME)] = None,
) -> TokenResponse:
    _require_csrf_token(csrf_cookie, csrf_header)
    if refresh_token is None:
        raise _invalid_credentials()
    token_payload = _decode_token_payload(refresh_token, expected_token_kind="refresh")
    user_id = UUID(str(token_payload["sub"]))
    jti = str(token_payload["jti"])
    user = session.get(User, user_id)
    if user is None or not user.is_active:
        _clear_auth_cookies(response)
        raise _invalid_credentials()
    if token_payload.get("tenant_id") != str(user.tenant_id):
        _clear_auth_cookies(response)
        raise _invalid_credentials()
    token_record = _refresh_token_record(
        session,
        jti=jti,
        tenant_id=user.tenant_id,
        user_id=user.user_id,
        for_update=True,
    )
    if token_record is None:
        _clear_auth_cookies(response)
        raise _invalid_credentials()
    now = datetime.now(UTC)
    if token_record.revoked_at is not None:
        token_record.reuse_detected_at = now
        _revoke_active_refresh_tokens(session, user_id=user.user_id)
        session.commit()
        _clear_auth_cookies(response)
        raise _invalid_credentials()
    if _as_aware_utc(token_record.expires_at) <= now or token_record.user_id != user.user_id:
        _clear_auth_cookies(response)
        raise _invalid_credentials()
    token_record.revoked_at = now
    token_response, replacement_jti = _token_response_with_jti(
        session,
        user,
        commit=False,
        response=response,
    )
    token_record.replaced_by_jti_hash = _jti_hash(replacement_jti)
    session.commit()
    return token_response


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    payload: LogoutRequest,
    response: Response,
    session: Annotated[Session, Depends(get_session)],
    refresh_token: Annotated[str | None, Cookie(alias=REFRESH_COOKIE_NAME)] = None,
    csrf_cookie: Annotated[str | None, Cookie(alias=CSRF_COOKIE_NAME)] = None,
    csrf_header: Annotated[str | None, Header(alias=CSRF_HEADER_NAME)] = None,
) -> Response:
    csrf_valid = (
        csrf_cookie is not None
        and csrf_header is not None
        and secrets.compare_digest(csrf_cookie, csrf_header)
    )
    if not csrf_valid:
        _revoke_refresh_cookie_token(session, refresh_token)
        _clear_auth_cookies(response)
        response.status_code = status.HTTP_204_NO_CONTENT
        return response
    if refresh_token is None:
        _clear_auth_cookies(response)
        response.status_code = status.HTTP_204_NO_CONTENT
        return response
    try:
        token_payload = _decode_token_payload(refresh_token, expected_token_kind="refresh")
        user_id = UUID(str(token_payload["sub"]))
        jti = str(token_payload["jti"])
    except HTTPException:
        _clear_auth_cookies(response)
        response.status_code = status.HTTP_204_NO_CONTENT
        return response

    user = session.get(User, user_id)
    if user is None:
        _clear_auth_cookies(response)
        response.status_code = status.HTTP_204_NO_CONTENT
        return response
    try:
        _require_token_tenant_matches_user(token_payload, user)
    except HTTPException:
        _clear_auth_cookies(response)
        response.status_code = status.HTTP_204_NO_CONTENT
        return response

    token_record = _refresh_token_record(
        session,
        jti=jti,
        tenant_id=user.tenant_id,
        user_id=user.user_id,
    )
    if token_record is not None and token_record.revoked_at is None:
        token_record.revoked_at = datetime.now(UTC)
        session.commit()
    _clear_auth_cookies(response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


def get_current_user(
    session: Annotated[Session, Depends(get_session)],
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
    x_user_id: Annotated[UUID | None, Header(alias="X-User-Id")] = None,
) -> User:
    if authorization is not None:
        return _user_from_bearer_token(session, authorization, expected_token_kind="access")

    if x_user_id is None or not _local_header_fallback_enabled():
        detail = (
            "Missing X-User-Id header."
            if _local_header_fallback_enabled()
            else "Missing bearer token."
        )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=detail)

    user = session.get(User, x_user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user not found.",
        )
    return user


def get_optional_current_user(
    session: Annotated[Session, Depends(get_session)],
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
    x_user_id: Annotated[UUID | None, Header(alias="X-User-Id")] = None,
) -> User | None:
    if authorization is not None:
        return _user_from_bearer_token(session, authorization, expected_token_kind="access")

    if x_user_id is None:
        return None
    if not _local_header_fallback_enabled():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer token.",
        )

    user = session.get(User, x_user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user not found.",
        )
    return user


@router.get("/me", response_model=CurrentUserResponse)
def me(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> CurrentUserResponse:
    tenant = session.get(Tenant, current_user.tenant_id)
    if tenant is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated tenant not found.",
        )
    return CurrentUserResponse(
        user_id=current_user.user_id,
        tenant_id=current_user.tenant_id,
        firm_name=tenant.firm_name,
        email=current_user.email,
        name=current_user.name,
        role=current_user.role,
    )


def require_same_tenant(current_user: User, tenant_id: UUID) -> None:
    if current_user.tenant_id != tenant_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Authenticated user does not belong to tenant.",
        )


def resolve_tenant_id(current_user: User) -> UUID:
    return current_user.tenant_id


def require_role(current_user: User, allowed_roles: set[UserRole]) -> None:
    if current_user.role not in allowed_roles:
        allowed = ", ".join(sorted(role.value for role in allowed_roles))
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Action requires one of these roles: {allowed}.",
        )


def _create_token(user: User, *, token_kind: TokenKind, expires_delta: timedelta) -> str:
    token, _jti, _expires_at = _create_token_with_claims(
        user,
        token_kind=token_kind,
        expires_delta=expires_delta,
    )
    return token


def _create_token_with_claims(
    user: User,
    *,
    token_kind: TokenKind,
    expires_delta: timedelta,
) -> tuple[str, str, datetime]:
    expires_at = datetime.now(UTC) + expires_delta
    issued_at = datetime.now(UTC)
    jti = str(uuid4())
    payload = {
        "sub": str(user.user_id),
        "tenant_id": str(user.tenant_id),
        "type": token_kind,
        "jti": jti,
        "exp": expires_at,
        "iat": issued_at,
    }
    token = str(jwt.encode(payload, get_settings().secret_key, algorithm=ALGORITHM))
    return token, jti, expires_at


def _decode_token(token: str, *, expected_token_kind: TokenKind) -> UUID:
    payload = _decode_token_payload(token, expected_token_kind=expected_token_kind)
    try:
        return UUID(str(payload["sub"]))
    except (KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token.",
        ) from exc


def _decode_token_payload(token: str, *, expected_token_kind: TokenKind) -> dict:
    try:
        payload = jwt.decode(token, get_settings().secret_key, algorithms=[ALGORITHM])
        if payload.get("type") != expected_token_kind:
            raise JWTError("Unexpected token type.")
        subject = payload.get("sub")
        if not isinstance(subject, str):
            raise JWTError("Missing token subject.")
        jti = payload.get("jti")
        if not isinstance(jti, str):
            raise JWTError("Missing token identifier.")
        if "exp" not in payload:
            raise JWTError("Missing token expiration.")
        return payload
    except (JWTError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token.",
        ) from exc


def _user_from_bearer_token(
    session: Session,
    authorization: str,
    *,
    expected_token_kind: TokenKind,
) -> User:
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authorization header must use Bearer token.",
        )
    payload = _decode_token_payload(token, expected_token_kind=expected_token_kind)
    try:
        user_id = UUID(str(payload["sub"]))
    except (KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token.",
        ) from exc
    user = session.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user not found.",
        )
    _require_token_tenant_matches_user(payload, user)
    return user


def _token_response(
    session: Session,
    user: User,
    *,
    response: Response,
    commit: bool = True,
) -> TokenResponse:
    token_response, _refresh_jti = _token_response_with_jti(
        session,
        user,
        commit=commit,
        response=response,
    )
    return token_response


def _token_response_with_jti(
    session: Session,
    user: User,
    *,
    commit: bool,
    response: Response,
) -> tuple[TokenResponse, str]:
    settings = get_settings()
    refresh_token, refresh_jti, refresh_expires_at = _create_token_with_claims(
        user,
        token_kind="refresh",
        expires_delta=timedelta(days=settings.refresh_token_expire_days),
    )
    session.add(
        RefreshTokenSession(
            tenant_id=user.tenant_id,
            user_id=user.user_id,
            jti_hash=_jti_hash(refresh_jti),
            expires_at=refresh_expires_at,
        )
    )
    if commit:
        session.commit()
    csrf_token = secrets.token_urlsafe(32)
    _set_auth_cookies(
        response,
        refresh_token=refresh_token,
        csrf_token=csrf_token,
        refresh_max_age=settings.refresh_token_expire_days * 24 * 60 * 60,
    )
    token_response = TokenResponse(
        access_token=create_access_token(user),
        csrf_token=csrf_token,
        expires_in=settings.access_token_expire_minutes * 60,
    )
    return token_response, refresh_jti


def _set_auth_cookies(
    response: Response,
    *,
    refresh_token: str,
    csrf_token: str,
    refresh_max_age: int,
) -> None:
    secure = not get_settings().local_or_test
    response.set_cookie(
        REFRESH_COOKIE_NAME,
        refresh_token,
        httponly=True,
        max_age=refresh_max_age,
        path="/auth",
        samesite="lax",
        secure=secure,
    )
    response.set_cookie(
        CSRF_COOKIE_NAME,
        csrf_token,
        httponly=False,
        max_age=refresh_max_age,
        path="/",
        samesite="lax",
        secure=secure,
    )


def _clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(REFRESH_COOKIE_NAME, path="/auth", samesite="lax")
    response.delete_cookie(CSRF_COOKIE_NAME, path="/", samesite="lax")


def _require_csrf_token(csrf_cookie: str | None, csrf_header: str | None) -> None:
    if csrf_cookie is None or csrf_header is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="CSRF token required.")
    if not secrets.compare_digest(csrf_cookie, csrf_header):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="CSRF token mismatch.")


def _refresh_token_record(
    session: Session,
    *,
    jti: str,
    tenant_id: UUID,
    user_id: UUID,
    for_update: bool = False,
) -> RefreshTokenSession | None:
    query = select(RefreshTokenSession).where(
        RefreshTokenSession.jti_hash == _jti_hash(jti),
        RefreshTokenSession.tenant_id == tenant_id,
        RefreshTokenSession.user_id == user_id,
    )
    if for_update:
        query = query.with_for_update()
    return session.scalar(query)


def _revoke_active_refresh_tokens(session: Session, *, user_id: UUID) -> None:
    now = datetime.now(UTC)
    for token_record in session.scalars(
        select(RefreshTokenSession).where(
            RefreshTokenSession.user_id == user_id,
            RefreshTokenSession.revoked_at.is_(None),
        )
    ):
        token_record.revoked_at = now


def _revoke_refresh_cookie_token(session: Session, refresh_token: str | None) -> None:
    if refresh_token is None:
        return
    try:
        token_payload = _decode_token_payload(refresh_token, expected_token_kind="refresh")
        user_id = UUID(str(token_payload["sub"]))
        jti = str(token_payload["jti"])
    except HTTPException:
        return
    user = session.get(User, user_id)
    if user is None:
        return
    try:
        _require_token_tenant_matches_user(token_payload, user)
    except HTTPException:
        return
    token_record = _refresh_token_record(
        session,
        jti=jti,
        tenant_id=user.tenant_id,
        user_id=user.user_id,
    )
    if token_record is not None and token_record.revoked_at is None:
        token_record.revoked_at = datetime.now(UTC)
        session.commit()


def _jti_hash(jti: str) -> str:
    return hashlib.sha256(jti.encode("utf-8")).hexdigest()


def _as_aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _invalid_credentials() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid email or password.",
    )


def _local_header_fallback_enabled() -> bool:
    settings = get_settings()
    return settings.allow_local_header_auth and settings.app_env in {"local", "development", "test"}


def _require_token_tenant_matches_user(payload: dict, user: User) -> None:
    if payload.get("tenant_id") != str(user.tenant_id):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token.",
        )
