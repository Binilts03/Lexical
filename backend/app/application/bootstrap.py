from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.api.auth import hash_password, verify_password
from app.core.config import Settings, get_settings
from app.persistence.models import Tenant, User, UserRole
from app.persistence.session import get_session_factory


def bootstrap_configured_admin(
    settings: Settings | None = None,
    session_factory: sessionmaker[Session] | None = None,
) -> None:
    resolved = settings or get_settings()
    if not resolved.bootstrap_admin_email or not resolved.bootstrap_admin_password:
        return

    resolved_session_factory = session_factory or get_session_factory()
    with resolved_session_factory() as session:
        email = resolved.bootstrap_admin_email.strip().lower()
        user = session.scalar(select(User).where(User.email == email))
        if user is None:
            tenant = Tenant(firm_name=resolved.bootstrap_firm_name.strip())
            session.add(tenant)
            session.flush()
            session.add(
                User(
                    email=email,
                    is_active=True,
                    name=resolved.bootstrap_admin_name.strip(),
                    password_hash=hash_password(resolved.bootstrap_admin_password),
                    role=UserRole.FIRM_ADMIN,
                    tenant_id=tenant.tenant_id,
                )
            )
            session.commit()
            return

        tenant = session.get(Tenant, user.tenant_id)
        if tenant is not None and tenant.firm_name != resolved.bootstrap_firm_name.strip():
            tenant.firm_name = resolved.bootstrap_firm_name.strip()
        user.name = resolved.bootstrap_admin_name.strip()
        user.role = UserRole.FIRM_ADMIN
        user.is_active = True
        if user.password_hash is None or not verify_password(
            resolved.bootstrap_admin_password,
            user.password_hash,
        ):
            user.password_hash = hash_password(resolved.bootstrap_admin_password)
        session.commit()
