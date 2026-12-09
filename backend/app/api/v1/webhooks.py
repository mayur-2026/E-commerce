from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload
import stripe

from app.core.config import Settings, get_settings
from app.core.deps import get_client_ip, get_db
from app.models.order import Order
from app.services.orders import _commit_reserved_inventory, _release_reserved_inventory
from app.services.policy import record_audit_event

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


@router.post(
    "/stripe",
    summary="Handle Stripe Test Mode webhook events with signature verification",
)
async def stripe_webhook(
    request: Request,
    stripe_signature: str | None = Header(default=None, alias="Stripe-Signature"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    if not settings.STRIPE_WEBHOOK_SECRET:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Stripe webhook secret is not configured.",
        )
    if not stripe_signature:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing Stripe-Signature header.",
        )

    payload = await request.body()
    try:
        event = stripe.Webhook.construct_event(
            payload=payload,
            sig_header=stripe_signature,
            secret=settings.STRIPE_WEBHOOK_SECRET,
        )
    except (ValueError, stripe.SignatureVerificationError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid Stripe webhook signature or payload.",
        ) from exc

    event_type = event.get("type", "")
    intent = event.get("data", {}).get("object", {})
    pi_id = intent.get("id")

    if pi_id:
        order = (
            db.execute(
                select(Order)
                .options(joinedload(Order.items))
                .where(Order.stripe_payment_intent_id == pi_id)
            )
            .unique()
            .scalar_one_or_none()
        )
        if order:
            if event_type == "payment_intent.succeeded" and order.payment_status != "paid":
                if order.status == "pending_payment":
                    _commit_reserved_inventory(order, db)
                order.status = "confirmed"
                order.payment_status = "paid"
                record_audit_event(
                    db,
                    action="webhook.stripe.payment_succeeded",
                    actor_type="system",
                    agent_key_id=order.agent_key_id,
                    resource_type="order",
                    resource_id=order.id,
                    details={"payment_intent_id": pi_id},
                    ip_address=get_client_ip(request),
                )
                db.commit()
            elif event_type == "payment_intent.payment_failed" and order.payment_status != "paid":
                if order.status == "pending_payment":
                    _release_reserved_inventory(order, db)
                order.status = "failed"
                order.payment_status = "failed"
                record_audit_event(
                    db,
                    action="webhook.stripe.payment_failed",
                    outcome="error",
                    actor_type="system",
                    agent_key_id=order.agent_key_id,
                    resource_type="order",
                    resource_id=order.id,
                    details={"payment_intent_id": pi_id},
                    ip_address=get_client_ip(request),
                )
                db.commit()

    return {"received": "true", "event_type": event_type}
