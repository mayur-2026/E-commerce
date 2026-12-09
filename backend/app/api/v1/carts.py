from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.deps import get_client_ip, get_db, require_agent_scopes
from app.core.security import AgentScope
from app.models.agent import AgentApiKey
from app.models.cart import Cart
from app.schemas.cart import CartItemAdd, CartItemUpdate, CartQuoteResponse, CartResponse
from app.services.cart import (
    add_item_to_cart,
    build_cart_quote,
    build_cart_response,
    clear_cart_items,
    get_or_create_active_cart,
    get_owned_cart_or_404,
    load_cart_with_items,
    update_cart_item_quantity,
)
from app.services.idempotency import (
    compute_request_hash,
    get_idempotent_replay,
    save_idempotent_response,
)
from app.services.policy import record_audit_event

router = APIRouter(prefix="/carts", tags=["cart-management"])


@router.get(
    "/active",
    response_model=CartResponse,
    summary="Get or create Zivva's active shopping cart with server-side totals & policy check",
)
def get_active_cart(
    agent_key: AgentApiKey = Depends(require_agent_scopes(AgentScope.CART_READ)),
    db: Session = Depends(get_db),
) -> CartResponse:
    cart = get_or_create_active_cart(db, agent_key)
    return build_cart_response(db, cart, agent_key)


@router.post(
    "",
    response_model=CartResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new active shopping cart (or return current active cart)",
)
def create_cart(
    request: Request,
    agent_key: AgentApiKey = Depends(require_agent_scopes(AgentScope.CART_WRITE)),
    db: Session = Depends(get_db),
) -> CartResponse:
    cart = get_or_create_active_cart(db, agent_key)
    record_audit_event(
        db,
        action="cart.accessed_or_created",
        agent_key_id=agent_key.id,
        resource_type="cart",
        resource_id=cart.id,
        ip_address=get_client_ip(request),
    )
    db.commit()
    reloaded = load_cart_with_items(db, cart.id)
    assert reloaded is not None
    return build_cart_response(db, reloaded, agent_key)


@router.get(
    "/{cart_id}",
    response_model=CartResponse,
    summary="Retrieve a cart by ID",
)
def get_cart(
    cart_id: str,
    agent_key: AgentApiKey = Depends(require_agent_scopes(AgentScope.CART_READ)),
    db: Session = Depends(get_db),
) -> CartResponse:
    cart = get_owned_cart_or_404(db, cart_id, agent_key.id)
    return build_cart_response(db, cart, agent_key)


@router.post(
    "/{cart_id}/items",
    response_model=CartResponse,
    summary="Add a product to cart (or increment quantity) with stock validation",
)
def add_cart_item(
    cart_id: str,
    payload: CartItemAdd,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    agent_key: AgentApiKey = Depends(require_agent_scopes(AgentScope.CART_WRITE)),
    db: Session = Depends(get_db),
) -> CartResponse | JSONResponse:
    endpoint = f"POST /carts/{cart_id}/items"
    req_hash = compute_request_hash({"cart_id": cart_id, **payload.model_dump()})

    if idempotency_key:
        replay = get_idempotent_replay(
            db,
            agent_key_id=agent_key.id,
            endpoint=endpoint,
            idempotency_key=idempotency_key,
            request_hash=req_hash,
        )
        if replay is not None:
            code, body = replay
            return JSONResponse(status_code=code, content=body)

    cart = get_owned_cart_or_404(db, cart_id, agent_key.id)
    updated_cart = add_item_to_cart(
        db,
        cart=cart,
        product_id=payload.product_id,
        quantity=payload.quantity,
    )
    response_model = build_cart_response(db, updated_cart, agent_key)
    record_audit_event(
        db,
        action="cart.item_added",
        agent_key_id=agent_key.id,
        resource_type="cart",
        resource_id=cart.id,
        details={"product_id": payload.product_id, "quantity": payload.quantity},
        ip_address=get_client_ip(request),
    )

    if idempotency_key:
        save_idempotent_response(
            db,
            agent_key_id=agent_key.id,
            endpoint=endpoint,
            idempotency_key=idempotency_key,
            request_hash=req_hash,
            response_status_code=status.HTTP_200_OK,
            response_body=response_model.model_dump(mode="json"),
        )
    db.commit()
    return response_model


@router.patch(
    "/{cart_id}/items/{item_id}",
    response_model=CartResponse,
    summary="Update cart item quantity (0 removes item)",
)
def update_item(
    cart_id: str,
    item_id: str,
    payload: CartItemUpdate,
    request: Request,
    agent_key: AgentApiKey = Depends(require_agent_scopes(AgentScope.CART_WRITE)),
    db: Session = Depends(get_db),
) -> CartResponse:
    cart = get_owned_cart_or_404(db, cart_id, agent_key.id)
    updated_cart = update_cart_item_quantity(
        db,
        cart=cart,
        item_id=item_id,
        quantity=payload.quantity,
    )
    record_audit_event(
        db,
        action="cart.item_updated",
        agent_key_id=agent_key.id,
        resource_type="cart",
        resource_id=cart.id,
        details={"item_id": item_id, "quantity": payload.quantity},
        ip_address=get_client_ip(request),
    )
    db.commit()
    return build_cart_response(db, updated_cart, agent_key)


@router.delete(
    "/{cart_id}/items/{item_id}",
    response_model=CartResponse,
    summary="Remove an item from the cart",
)
def delete_item(
    cart_id: str,
    item_id: str,
    request: Request,
    agent_key: AgentApiKey = Depends(require_agent_scopes(AgentScope.CART_WRITE)),
    db: Session = Depends(get_db),
) -> CartResponse:
    cart = get_owned_cart_or_404(db, cart_id, agent_key.id)
    updated_cart = update_cart_item_quantity(db, cart=cart, item_id=item_id, quantity=0)
    record_audit_event(
        db,
        action="cart.item_removed",
        agent_key_id=agent_key.id,
        resource_type="cart",
        resource_id=cart.id,
        details={"item_id": item_id},
        ip_address=get_client_ip(request),
    )
    db.commit()
    return build_cart_response(db, updated_cart, agent_key)


@router.post(
    "/{cart_id}/clear",
    response_model=CartResponse,
    summary="Remove all items from an active cart",
)
def clear_cart(
    cart_id: str,
    request: Request,
    agent_key: AgentApiKey = Depends(require_agent_scopes(AgentScope.CART_WRITE)),
    db: Session = Depends(get_db),
) -> CartResponse:
    cart = get_owned_cart_or_404(db, cart_id, agent_key.id)
    updated_cart = clear_cart_items(db, cart)
    record_audit_event(
        db,
        action="cart.cleared",
        agent_key_id=agent_key.id,
        resource_type="cart",
        resource_id=cart.id,
        ip_address=get_client_ip(request),
    )
    db.commit()
    return build_cart_response(db, updated_cart, agent_key)


@router.post(
    "/{cart_id}/quote",
    response_model=CartQuoteResponse,
    summary="Validate inventory, server-side pricing, and agent policy guardrails before checkout",
)
def quote_cart_for_checkout(
    cart_id: str,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    agent_key: AgentApiKey = Depends(require_agent_scopes(AgentScope.CART_READ)),
    db: Session = Depends(get_db),
) -> CartQuoteResponse | JSONResponse:
    endpoint = f"POST /carts/{cart_id}/quote"
    req_hash = compute_request_hash({"cart_id": cart_id})

    if idempotency_key:
        replay = get_idempotent_replay(
            db,
            agent_key_id=agent_key.id,
            endpoint=endpoint,
            idempotency_key=idempotency_key,
            request_hash=req_hash,
        )
        if replay is not None:
            code, body = replay
            return JSONResponse(status_code=code, content=body)

    cart = get_owned_cart_or_404(db, cart_id, agent_key.id)
    quote = build_cart_quote(db, cart, agent_key)

    if idempotency_key:
        save_idempotent_response(
            db,
            agent_key_id=agent_key.id,
            endpoint=endpoint,
            idempotency_key=idempotency_key,
            request_hash=req_hash,
            response_status_code=status.HTTP_200_OK,
            response_body=quote.model_dump(mode="json"),
        )
        db.commit()

    return quote
