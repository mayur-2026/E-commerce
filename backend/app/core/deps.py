from collections.abc import Generator
from datetime import datetime, timezone
from typing import Callable

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.security import (
    AgentScope,
    extract_key_prefix,
    verify_admin_key,
    verify_admin_token,
    verify_api_key,
    verify_customer_token,
)
from app.db.session import SessionLocal
from app.models.admin_user import AdminUser
from app.models.agent import AgentApiKey
from app.models.customer import Customer
from app.services.payments import PaymentGateway, build_payment_gateway
from app.services.policy import record_audit_event


def get_payment_gateway(
    settings: Settings = Depends(get_settings),
) -> PaymentGateway:
    return build_payment_gateway(settings)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None


def _extract_agent_credential(
    x_api_key: str | None,
    authorization: str | None,
) -> str | None:
    if x_api_key:
        return x_api_key.strip()
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return None


def authenticate_agent_key(
    request: Request,
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    authorization: str | None = Header(default=None, alias="Authorization"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AgentApiKey:
    """Validate Zivva's API key from X-API-Key or Authorization: Bearer header."""
    raw_key = _extract_agent_credential(x_api_key, authorization)
    ip_address = get_client_ip(request)

    if not raw_key:
        record_audit_event(
            db,
            action="auth.agent_key.missing",
            outcome="denied",
            actor_type="agent",
            ip_address=ip_address,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing agent API key. Provide X-API-Key or Authorization: Bearer header.",
        )

    prefix = extract_key_prefix(raw_key)
    if not prefix:
        record_audit_event(
            db,
            action="auth.agent_key.invalid_format",
            outcome="denied",
            actor_type="agent",
            ip_address=ip_address,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid agent API key format.",
        )

    agent_key = db.execute(
        select(AgentApiKey).where(AgentApiKey.key_prefix == prefix)
    ).scalar_one_or_none()

    if not agent_key or not verify_api_key(raw_key, agent_key.key_hash, settings.API_KEY_PEPPER):
        record_audit_event(
            db,
            action="auth.agent_key.invalid",
            outcome="denied",
            actor_type="agent",
            details={"key_prefix": prefix},
            ip_address=ip_address,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid agent API key.",
        )

    if not agent_key.is_active:
        record_audit_event(
            db,
            action="auth.agent_key.revoked",
            outcome="denied",
            actor_type="agent",
            agent_key_id=agent_key.id,
            ip_address=ip_address,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Agent API key is inactive or revoked.",
        )

    now = datetime.now(timezone.utc)
    if agent_key.expires_at is not None:
        expires_at = (
            agent_key.expires_at.replace(tzinfo=timezone.utc)
            if agent_key.expires_at.tzinfo is None
            else agent_key.expires_at
        )
        if expires_at <= now:
            record_audit_event(
                db,
                action="auth.agent_key.expired",
                outcome="denied",
                actor_type="agent",
                agent_key_id=agent_key.id,
                ip_address=ip_address,
            )
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Agent API key has expired.",
            )

    agent_key.last_used_at = now
    db.commit()
    db.refresh(agent_key)
    return agent_key


def require_agent_scopes(*required_scopes: AgentScope | str) -> Callable[..., AgentApiKey]:
    """Dependency factory enforcing that the authenticated Zivva key holds required scopes."""
    required = [str(scope) for scope in required_scopes]

    def _dependency(
        request: Request,
        agent_key: AgentApiKey = Depends(authenticate_agent_key),
        db: Session = Depends(get_db),
    ) -> AgentApiKey:
        granted = set(agent_key.scopes or [])
        missing = [scope for scope in required if scope not in granted]
        if missing:
            record_audit_event(
                db,
                action="auth.agent_key.insufficient_scope",
                outcome="denied",
                actor_type="agent",
                agent_key_id=agent_key.id,
                details={"missing_scopes": missing, "path": request.url.path},
                ip_address=get_client_ip(request),
            )
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Missing required scope(s): {', '.join(missing)}",
            )
        return agent_key

    return _dependency


def require_admin_key(
    request: Request,
    x_admin_key: str | None = Header(default=None, alias="X-Admin-Key"),
    authorization: str | None = Header(default=None, alias="Authorization"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> str:
    """Protect admin endpoints via Admin Bearer Token (UI) or X-Admin-Key (CLI/automation)."""
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
        admin_id = verify_admin_token(token, settings.CUSTOMER_TOKEN_SECRET)
        if admin_id:
            admin_user = db.get(AdminUser, admin_id)
            if admin_user and admin_user.is_active:
                return admin_user.id

    if x_admin_key and verify_admin_key(x_admin_key.strip(), settings.ADMIN_API_KEY):
        return "admin"

    record_audit_event(
        db,
        action="auth.admin.denied",
        outcome="denied",
        actor_type="admin",
        details={"path": request.url.path},
        ip_address=get_client_ip(request),
    )
    db.commit()
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or missing admin credentials.",
    )


def authenticate_admin_user(
    authorization: str | None = Header(default=None, alias="Authorization"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AdminUser:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing admin bearer token.",
        )
    token = authorization[7:].strip()
    admin_id = verify_admin_token(token, settings.CUSTOMER_TOKEN_SECRET)
    if not admin_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired admin session token.",
        )
    admin_user = db.get(AdminUser, admin_id)
    if not admin_user or not admin_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Admin account not found or inactive.",
        )
    return admin_user


def authenticate_customer(
    authorization: str | None = Header(default=None, alias="Authorization"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Customer:
    """Authenticate a website shopper via Authorization: Bearer zvc_... token."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing customer bearer token.",
        )
    token = authorization[7:].strip()
    customer_id = verify_customer_token(token, settings.CUSTOMER_TOKEN_SECRET)
    if not customer_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired customer session token.",
        )
    customer = db.get(Customer, customer_id)
    if not customer or not customer.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Customer account not found or inactive.",
        )
    return customer
