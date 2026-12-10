from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.deps import (
    get_client_ip,
    get_db,
    get_payment_gateway,
    require_agent_scopes,
)
from app.core.security import AgentScope
from app.models.agent import AgentApiKey
from app.schemas.order import (
    CheckoutRequest,
    CustomerRefundRequest,
    OrderListResponse,
    OrderPaymentStatusResponse,
    OrderPublic,
)
from app.services.idempotency import (
    compute_request_hash,
    get_idempotent_replay,
    save_idempotent_response,
)
from app.services.orders import (
    execute_autonomous_checkout,
    get_agent_order_or_404,
    get_order_payment_status,
    list_agent_orders,
    request_order_refund,
)
from app.services.payments import PaymentGateway

router = APIRouter(prefix="/orders", tags=["orders-and-checkout"])


@router.post(
    "/checkout",
    response_model=OrderPublic,
    status_code=status.HTTP_201_CREATED,
    summary="Autonomously checkout cart, verify Stripe Test Mode payment, and create an order",
)
def checkout_order(
    payload: CheckoutRequest,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    agent_key: AgentApiKey = Depends(require_agent_scopes(AgentScope.ORDERS_WRITE)),
    db: Session = Depends(get_db),
    payment_gateway: PaymentGateway = Depends(get_payment_gateway),
) -> JSONResponse:
    if not idempotency_key or not idempotency_key.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing required Idempotency-Key header for autonomous checkout.",
        )

    clean_idem_key = idempotency_key.strip()
    endpoint = "POST /orders/checkout"
    req_hash = compute_request_hash(payload.model_dump())

    replay = get_idempotent_replay(
        db,
        agent_key_id=agent_key.id,
        endpoint=endpoint,
        idempotency_key=clean_idem_key,
        request_hash=req_hash,
    )
    if replay is not None:
        code, body = replay
        return JSONResponse(status_code=code, content=body)

    status_code, body = execute_autonomous_checkout(
        db,
        agent_key=agent_key,
        payload=payload,
        payment_gateway=payment_gateway,
        ip_address=get_client_ip(request),
    )

    save_idempotent_response(
        db,
        agent_key_id=agent_key.id,
        endpoint=endpoint,
        idempotency_key=clean_idem_key,
        request_hash=req_hash,
        response_status_code=status_code,
        response_body=body,
    )
    db.commit()
    return JSONResponse(status_code=status_code, content=body)


@router.get(
    "",
    response_model=OrderListResponse,
    summary="Retrieve Zivva's purchase history",
)
def get_order_history(
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    agent_key: AgentApiKey = Depends(require_agent_scopes(AgentScope.ORDERS_READ)),
    db: Session = Depends(get_db),
) -> OrderListResponse:
    return list_agent_orders(
        db,
        agent_key_id=agent_key.id,
        status_filter=status_filter,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{order_id}",
    response_model=OrderPublic,
    summary="Retrieve order details, status, and payment status by ID or order number",
)
def get_order_detail(
    order_id: str,
    agent_key: AgentApiKey = Depends(require_agent_scopes(AgentScope.ORDERS_READ)),
    db: Session = Depends(get_db),
) -> OrderPublic:
    order = get_agent_order_or_404(db, order_id, agent_key.id)
    return OrderPublic.model_validate(order)


@router.get(
    "/{order_id}/payment-status",
    response_model=OrderPaymentStatusResponse,
    summary="Retrieve live payment verification status for an order",
)
def get_payment_status(
    order_id: str,
    agent_key: AgentApiKey = Depends(require_agent_scopes(AgentScope.ORDERS_READ)),
    db: Session = Depends(get_db),
    payment_gateway: PaymentGateway = Depends(get_payment_gateway),
) -> OrderPaymentStatusResponse:
    order = get_agent_order_or_404(db, order_id, agent_key.id)
    return get_order_payment_status(order, payment_gateway)


@router.post(
    "/{order_id}/refund-request",
    response_model=OrderPublic,
    summary="Request cancellation and a refund for a paid order; the store admin issues the refund",
)
def request_agent_refund(
    order_id: str,
    request: Request,
    payload: CustomerRefundRequest | None = None,
    agent_key: AgentApiKey = Depends(require_agent_scopes(AgentScope.ORDERS_WRITE)),
    db: Session = Depends(get_db),
) -> OrderPublic:
    order = get_agent_order_or_404(db, order_id, agent_key.id)
    request_order_refund(
        db,
        order,
        reason=payload.reason if payload else None,
        actor_type="agent",
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(order)
    return OrderPublic.model_validate(order)
