from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.agent import AgentApiKey
from app.models.audit import AuditLog
from app.models.order import Order


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    requires_approval: bool
    reason: str | None = None


def record_audit_event(
    db: Session,
    *,
    action: str,
    outcome: str = "success",
    actor_type: str = "agent",
    agent_key_id: str | None = None,
    customer_id: str | None = None,
    resource_type: str | None = None,
    resource_id: str | None = None,
    details: dict | None = None,
    ip_address: str | None = None,
) -> AuditLog:
    entry = AuditLog(
        agent_key_id=agent_key_id,
        customer_id=customer_id,
        actor_type=actor_type,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        outcome=outcome,
        details=details or {},
        ip_address=ip_address,
    )
    db.add(entry)
    return entry


def get_agent_daily_spend_cents(db: Session, agent_key_id: str, now: datetime | None = None) -> int:
    """Sum today's (UTC) committed or pending-approval order totals for an agent key."""
    current = now or datetime.now(timezone.utc)
    day_start = current.astimezone(timezone.utc).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    excluded_statuses = ("rejected", "cancelled", "failed")
    stmt = (
        select(func.coalesce(func.sum(Order.total_cents), 0))
        .where(Order.agent_key_id == agent_key_id)
        .where(Order.created_at >= day_start)
        .where(Order.status.not_in(excluded_statuses))
    )
    total = db.execute(stmt).scalar_one()
    return int(total or 0)


def evaluate_purchase_policy(
    db: Session,
    agent_key: AgentApiKey,
    *,
    order_total_cents: int,
    item_categories: Iterable[str],
) -> PolicyDecision:
    """Check whether an agent purchase complies with spending limits and category allowlists."""
    violations: list[str] = []

    if agent_key.allowed_categories is not None:
        allowed_set = {cat.strip().lower() for cat in agent_key.allowed_categories}
        disallowed = sorted(
            {cat for cat in item_categories if cat.strip().lower() not in allowed_set}
        )
        if disallowed:
            violations.append(
                f"Categories not allowed for this agent key: {', '.join(disallowed)}"
            )

    if order_total_cents > agent_key.per_order_limit_cents:
        violations.append(
            f"Order total ({order_total_cents} cents) exceeds per-order limit "
            f"({agent_key.per_order_limit_cents} cents)"
        )

    spent_today = get_agent_daily_spend_cents(db, agent_key.id)
    if spent_today + order_total_cents > agent_key.daily_limit_cents:
        violations.append(
            f"Daily spend ({spent_today + order_total_cents} cents) exceeds daily limit "
            f"({agent_key.daily_limit_cents} cents)"
        )

    if not violations:
        return PolicyDecision(allowed=True, requires_approval=False)

    reason = "; ".join(violations)
    if agent_key.require_approval_above_limit:
        return PolicyDecision(allowed=False, requires_approval=True, reason=reason)
    return PolicyDecision(allowed=False, requires_approval=False, reason=reason)
