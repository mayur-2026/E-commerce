import hashlib
import json
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.audit import IdempotencyRecord


def compute_request_hash(payload: Any) -> str:
    """Create a deterministic SHA-256 hash of a JSON-serializable request payload."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _resolve_actor_key(
    *,
    actor_key: str | None = None,
    agent_key_id: str | None = None,
    customer_id: str | None = None,
) -> str:
    if actor_key:
        return actor_key
    if agent_key_id:
        return f"agent:{agent_key_id}"
    if customer_id:
        return f"customer:{customer_id}"
    raise ValueError("One of actor_key, agent_key_id, or customer_id is required.")


def get_idempotent_replay(
    db: Session,
    *,
    endpoint: str,
    idempotency_key: str,
    request_hash: str,
    actor_key: str | None = None,
    agent_key_id: str | None = None,
    customer_id: str | None = None,
) -> tuple[int, dict] | None:
    """Return stored (status_code, body) if key exists with matching payload, or raise 409 on mismatch."""
    resolved = _resolve_actor_key(
        actor_key=actor_key,
        agent_key_id=agent_key_id,
        customer_id=customer_id,
    )
    record = db.execute(
        select(IdempotencyRecord).where(
            IdempotencyRecord.actor_key == resolved,
            IdempotencyRecord.endpoint == endpoint,
            IdempotencyRecord.idempotency_key == idempotency_key,
        )
    ).scalar_one_or_none()

    if not record:
        return None

    if record.request_hash != request_hash:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Idempotency-Key was already used with a different request payload.",
        )

    return record.response_status_code, record.response_body


def save_idempotent_response(
    db: Session,
    *,
    endpoint: str,
    idempotency_key: str,
    request_hash: str,
    response_status_code: int,
    response_body: dict,
    actor_key: str | None = None,
    agent_key_id: str | None = None,
    customer_id: str | None = None,
) -> IdempotencyRecord:
    resolved = _resolve_actor_key(
        actor_key=actor_key,
        agent_key_id=agent_key_id,
        customer_id=customer_id,
    )
    record = IdempotencyRecord(
        actor_key=resolved,
        agent_key_id=agent_key_id,
        customer_id=customer_id,
        endpoint=endpoint,
        idempotency_key=idempotency_key,
        request_hash=request_hash,
        response_status_code=response_status_code,
        response_body=response_body,
    )
    db.add(record)
    return record
