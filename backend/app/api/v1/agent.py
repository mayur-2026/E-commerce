from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import authenticate_agent_key, get_db
from app.models.agent import AgentApiKey
from app.schemas.auth import AgentIdentityResponse
from app.services.policy import get_agent_daily_spend_cents

router = APIRouter(prefix="/agent", tags=["agent-auth"])


@router.get(
    "/me",
    response_model=AgentIdentityResponse,
    summary="Inspect authenticated Zivva API key permissions and purchase limits",
)
def get_agent_identity(
    agent_key: AgentApiKey = Depends(authenticate_agent_key),
    db: Session = Depends(get_db),
) -> AgentIdentityResponse:
    spent_today = get_agent_daily_spend_cents(db, agent_key.id)
    remaining = max(0, agent_key.daily_limit_cents - spent_today)
    return AgentIdentityResponse(
        key_id=agent_key.id,
        name=agent_key.name,
        agent_identifier=agent_key.agent_identifier,
        key_prefix=agent_key.key_prefix,
        scopes=list(agent_key.scopes or []),
        per_order_limit_cents=agent_key.per_order_limit_cents,
        daily_limit_cents=agent_key.daily_limit_cents,
        spent_today_cents=spent_today,
        remaining_daily_limit_cents=remaining,
        allowed_categories=agent_key.allowed_categories,
        require_approval_above_limit=agent_key.require_approval_above_limit,
    )
