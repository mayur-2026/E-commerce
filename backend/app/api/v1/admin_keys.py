from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.deps import get_client_ip, get_db, require_admin_key
from app.core.security import generate_api_key, hash_api_key
from app.models.agent import AgentApiKey
from app.models.audit import AuditLog
from app.schemas.auth import (
    AgentKeyCreate,
    AgentKeyCreatedResponse,
    AgentKeyPublic,
    AgentKeyUpdate,
)
from app.schemas.common import AuditLogResponse, MessageResponse
from app.services.policy import record_audit_event

router = APIRouter(
    prefix="/admin",
    tags=["admin-agent-keys"],
    dependencies=[Depends(require_admin_key)],
)


@router.post(
    "/agent-keys",
    response_model=AgentKeyCreatedResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Issue a new scoped API key for Zivva",
)
def create_agent_key(
    payload: AgentKeyCreate,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AgentKeyCreatedResponse:
    raw_key, key_prefix = generate_api_key(settings.ENVIRONMENT)
    key_hash = hash_api_key(raw_key, settings.API_KEY_PEPPER)

    agent_key = AgentApiKey(
        name=payload.name,
        agent_identifier=payload.agent_identifier,
        key_prefix=key_prefix,
        key_hash=key_hash,
        scopes=payload.scopes,
        per_order_limit_cents=payload.per_order_limit_cents,
        daily_limit_cents=payload.daily_limit_cents,
        allowed_categories=payload.allowed_categories,
        require_approval_above_limit=payload.require_approval_above_limit,
        expires_at=payload.expires_at,
    )
    db.add(agent_key)
    db.flush()

    record_audit_event(
        db,
        action="admin.agent_key.created",
        outcome="success",
        actor_type="admin",
        agent_key_id=agent_key.id,
        resource_type="agent_api_key",
        resource_id=agent_key.id,
        details={
            "name": agent_key.name,
            "scopes": agent_key.scopes,
            "per_order_limit_cents": agent_key.per_order_limit_cents,
            "daily_limit_cents": agent_key.daily_limit_cents,
            "allowed_categories": agent_key.allowed_categories,
        },
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(agent_key)

    return AgentKeyCreatedResponse(
        api_key=raw_key,
        key=AgentKeyPublic.model_validate(agent_key),
    )


@router.get(
    "/agent-keys",
    response_model=list[AgentKeyPublic],
    summary="List configured agent API keys (secrets excluded)",
)
def list_agent_keys(db: Session = Depends(get_db)) -> list[AgentKeyPublic]:
    rows = db.execute(select(AgentApiKey).order_by(desc(AgentApiKey.created_at))).scalars().all()
    return [AgentKeyPublic.model_validate(row) for row in rows]


@router.patch(
    "/agent-keys/{key_id}",
    response_model=AgentKeyPublic,
    summary="Update spending limits, allowed categories, scopes, or active status",
)
def update_agent_key(
    key_id: str,
    payload: AgentKeyUpdate,
    request: Request,
    db: Session = Depends(get_db),
) -> AgentKeyPublic:
    agent_key = db.get(AgentApiKey, key_id)
    if not agent_key:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent API key not found.")

    updates = payload.model_dump(exclude_unset=True)
    clear_categories = updates.pop("clear_allowed_categories", False)
    if clear_categories:
        agent_key.allowed_categories = None
        updates.pop("allowed_categories", None)

    for field, value in updates.items():
        setattr(agent_key, field, value)

    record_audit_event(
        db,
        action="admin.agent_key.updated",
        outcome="success",
        actor_type="admin",
        agent_key_id=agent_key.id,
        resource_type="agent_api_key",
        resource_id=agent_key.id,
        details={"updated_fields": sorted(updates.keys()) + (["allowed_categories"] if clear_categories else [])},
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(agent_key)
    return AgentKeyPublic.model_validate(agent_key)


@router.delete(
    "/agent-keys/{key_id}",
    response_model=MessageResponse,
    summary="Revoke an agent API key",
)
def revoke_agent_key(
    key_id: str,
    request: Request,
    db: Session = Depends(get_db),
) -> MessageResponse:
    agent_key = db.get(AgentApiKey, key_id)
    if not agent_key:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent API key not found.")

    agent_key.is_active = False
    record_audit_event(
        db,
        action="admin.agent_key.revoked",
        outcome="success",
        actor_type="admin",
        agent_key_id=agent_key.id,
        resource_type="agent_api_key",
        resource_id=agent_key.id,
        ip_address=get_client_ip(request),
    )
    db.commit()
    return MessageResponse(message=f"Agent API key {agent_key.key_prefix} revoked.")


@router.get(
    "/audit-logs",
    response_model=list[AuditLogResponse],
    summary="Inspect recent agent and admin security audit logs",
)
def list_audit_logs(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[AuditLogResponse]:
    rows = (
        db.execute(select(AuditLog).order_by(desc(AuditLog.created_at)).limit(limit))
        .scalars()
        .all()
    )
    return [AuditLogResponse.model_validate(row) for row in rows]
