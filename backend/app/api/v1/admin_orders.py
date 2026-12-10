from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.deps import (
    get_client_ip,
    get_db,
    get_payment_gateway,
    require_admin_key,
)
from app.models.order import Order
from app.models.product import Inventory
from app.schemas.admin import AdminOrderUpdate, AdminRefundRequest
from app.schemas.order import ApprovalDecisionRequest, OrderListResponse, OrderPublic
from app.services.orders import (
    approve_pending_order,
    list_agent_orders,
    reject_pending_order,
)
from app.services.payments import PaymentGateway
from app.services.policy import record_audit_event

router = APIRouter(
    prefix="/admin/orders",
    tags=["admin-orders-approval"],
    dependencies=[Depends(require_admin_key)],
)


@router.get(
    "",
    response_model=OrderListResponse,
    summary="List all orders across web and zivva channels",
)
def admin_list_orders(
    status_filter: str | None = Query(default=None, alias="status"),
    approval_status: str | None = Query(default=None),
    channel: str | None = Query(default=None),
    agent_key_id: str | None = Query(default=None),
    customer_id: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> OrderListResponse:
    return list_agent_orders(
        db,
        agent_key_id=agent_key_id,
        customer_id=customer_id,
        channel_filter=channel,
        status_filter=status_filter,
        approval_status_filter=approval_status,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/{order_id}/approve",
    response_model=OrderPublic,
    summary="Approve a pending_approval order, process Stripe Test Mode payment, and confirm order",
)
def admin_approve_order(
    order_id: str,
    request: Request,
    payload: ApprovalDecisionRequest | None = None,
    db: Session = Depends(get_db),
    payment_gateway: PaymentGateway = Depends(get_payment_gateway),
) -> OrderPublic:
    payment_method = payload.payment_method if payload else "pm_card_visa"
    order = approve_pending_order(
        db,
        order_id=order_id,
        payment_method=payment_method,
        payment_gateway=payment_gateway,
        ip_address=get_client_ip(request),
    )
    return OrderPublic.model_validate(order)


@router.post(
    "/{order_id}/reject",
    response_model=OrderPublic,
    summary="Reject a pending_approval order and release reserved inventory",
)
def admin_reject_order(
    order_id: str,
    request: Request,
    payload: ApprovalDecisionRequest | None = None,
    db: Session = Depends(get_db),
) -> OrderPublic:
    reason = payload.reason if payload else None
    order = reject_pending_order(
        db,
        order_id=order_id,
        reason=reason,
        ip_address=get_client_ip(request),
    )
    return OrderPublic.model_validate(order)


@router.patch(
    "/{order_id}",
    response_model=OrderPublic,
    summary="Update order fulfillment or payment status from store admin",
)
def admin_update_order(
    order_id: str,
    payload: AdminOrderUpdate,
    request: Request,
    db: Session = Depends(get_db),
) -> OrderPublic:
    order = (
        db.execute(select(Order).options(joinedload(Order.items)).where(Order.id == order_id))
        .unique()
        .scalar_one_or_none()
    )
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")

    updates = payload.model_dump(exclude_unset=True)
    for field, value in updates.items():
        setattr(order, field, value)

    record_audit_event(
        db,
        action="admin.order.updated",
        actor_type="admin",
        agent_key_id=order.agent_key_id,
        customer_id=order.customer_id,
        resource_type="order",
        resource_id=order.id,
        details=updates,
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(order)
    return OrderPublic.model_validate(order)


@router.post(
    "/{order_id}/refund",
    response_model=OrderPublic,
    summary="Issue a refund for a paid order and optionally restock inventory",
)
def admin_refund_order(
    order_id: str,
    request: Request,
    payload: AdminRefundRequest | None = None,
    db: Session = Depends(get_db),
    payment_gateway: PaymentGateway = Depends(get_payment_gateway),
) -> OrderPublic:
    order = (
        db.execute(select(Order).options(joinedload(Order.items)).where(Order.id == order_id))
        .unique()
        .scalar_one_or_none()
    )
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    if order.payment_status != "paid":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Only paid orders can be refunded (current payment_status: '{order.payment_status}').",
        )

    if order.stripe_payment_intent_id:
        refunded_ok = payment_gateway.refund_payment(
            payment_intent_id=order.stripe_payment_intent_id,
            reason=payload.reason if payload else None,
        )
        if not refunded_ok:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Stripe Test Mode refund failed.",
            )

    restock = payload.restock if payload else True
    if restock:
        for item in order.items:
            inv = db.execute(
                select(Inventory).where(Inventory.product_id == item.product_id)
            ).scalar_one_or_none()
            if inv:
                inv.stock_quantity += item.quantity

    order.payment_status = "refunded"
    order.status = "cancelled"
    order.refund_status = "completed"
    if payload and payload.reason:
        order.notes = f"{order.notes or ''} | Refunded: {payload.reason}".strip(" |")

    record_audit_event(
        db,
        action="admin.order.refunded",
        actor_type="admin",
        agent_key_id=order.agent_key_id,
        customer_id=order.customer_id,
        resource_type="order",
        resource_id=order.id,
        details={
            "order_number": order.order_number,
            "restock": restock,
            "reason": payload.reason if payload else None,
            "refund_request_reason": order.refund_reason,
        },
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(order)
    return OrderPublic.model_validate(order)
