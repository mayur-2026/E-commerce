from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.config import Settings, get_settings
from app.core.deps import (
    authenticate_customer,
    get_client_ip,
    get_db,
    get_payment_gateway,
)
from app.core.security import create_customer_token, hash_password, verify_password
from app.models.customer import Customer
from app.models.product import Product
from app.schemas.cart import CartItemAdd, CartItemUpdate, CartResponse
from app.schemas.customer import (
    CustomerAuthResponse,
    CustomerLogin,
    CustomerPublic,
    CustomerRegister,
    CustomerUpdate,
)
from app.schemas.order import (
    CheckoutRequest,
    CustomerRefundRequest,
    GuestCheckoutRequest,
    GuestQuoteRequest,
    GuestQuoteResponse,
    OrderListResponse,
    OrderPublic,
)
from app.schemas.product import CategorySummary, ProductListResponse, ProductPublic
from app.services.cart import (
    add_item_to_cart,
    build_cart_response,
    clear_cart_items,
    get_or_create_active_cart,
    update_cart_item_quantity,
)
from app.services.catalog import list_categories, search_products, to_product_public
from app.services.idempotency import (
    compute_request_hash,
    get_idempotent_replay,
    save_idempotent_response,
)
from app.services.orders import (
    build_guest_quote,
    execute_checkout,
    execute_guest_checkout,
    get_agent_order_or_404,
    list_agent_orders,
    request_order_refund,
)
from app.services.payments import PaymentGateway
from app.services.policy import record_audit_event

router = APIRouter(prefix="/storefront", tags=["storefront-customer-web"])


# ---------------------------------------------------------------------------
# Public Catalog Discovery (Website Channel)
# ---------------------------------------------------------------------------


@router.get(
    "/payment-config",
    summary="Get public Stripe publishable key for storefront checkout",
)
def get_storefront_payment_config(
    settings: Settings = Depends(get_settings),
) -> dict[str, str | bool]:
    pub = settings.STRIPE_PUBLISHABLE_KEY.strip()
    return {
        "stripe_publishable_key": pub if pub.startswith("pk_") else "",
        "stripe_enabled": bool(pub.startswith("pk_") and settings.STRIPE_SECRET_KEY.startswith("sk_")),
    }


@router.get(
    "/products",
    response_model=ProductListResponse,
    summary="Browse & search products on the Customer Storefront",
)
def storefront_products(
    q: str | None = Query(default=None),
    category: str | None = Query(default=None),
    min_price_cents: int | None = Query(default=None, ge=0),
    max_price_cents: int | None = Query(default=None, ge=0),
    min_price: float | None = Query(default=None, ge=0),
    max_price: float | None = Query(default=None, ge=0),
    in_stock_only: bool = Query(default=False),
    sort_by: str = Query(
        default="newest",
        pattern="^(newest|price_asc|price_desc|name_asc)$",
    ),
    limit: int = Query(default=24, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> ProductListResponse:
    return search_products(
        db,
        q=q,
        category=category,
        min_price_cents=min_price_cents,
        max_price_cents=max_price_cents,
        min_price=min_price,
        max_price=max_price,
        in_stock_only=in_stock_only,
        sort_by=sort_by,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/products/categories",
    response_model=list[CategorySummary],
    summary="List categories for the Customer Storefront",
)
def storefront_categories(db: Session = Depends(get_db)) -> list[CategorySummary]:
    return list_categories(db)


@router.get(
    "/products/{product_id}",
    response_model=ProductPublic,
    summary="Get product detail by ID or SKU on the Customer Storefront",
)
def storefront_product_detail(
    product_id: str,
    db: Session = Depends(get_db),
) -> ProductPublic:
    product = db.execute(
        select(Product)
        .options(joinedload(Product.inventory))
        .where((Product.id == product_id) | (Product.sku == product_id))
    ).scalar_one_or_none()
    if not product or not product.is_active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")
    return to_product_public(product)


# ---------------------------------------------------------------------------
# Customer Authentication
# ---------------------------------------------------------------------------


@router.post(
    "/auth/register",
    response_model=CustomerAuthResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new website customer account",
)
def register_customer(
    payload: CustomerRegister,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> CustomerAuthResponse:
    existing = db.execute(
        select(Customer).where(Customer.email == payload.email)
    ).scalar_one_or_none()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    customer = Customer(
        email=payload.email,
        full_name=payload.full_name.strip(),
        phone=payload.phone,
        password_hash=hash_password(payload.password),
        default_shipping_address={},
        is_active=True,
    )
    db.add(customer)
    db.flush()

    record_audit_event(
        db,
        action="customer.registered",
        actor_type="customer",
        customer_id=customer.id,
        resource_type="customer",
        resource_id=customer.id,
        details={"email": customer.email},
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(customer)

    token = create_customer_token(
        customer.id,
        settings.CUSTOMER_TOKEN_SECRET,
        settings.CUSTOMER_TOKEN_TTL_HOURS,
    )
    return CustomerAuthResponse(
        access_token=token,
        customer=CustomerPublic.model_validate(customer),
    )


@router.post(
    "/auth/login",
    response_model=CustomerAuthResponse,
    summary="Sign in as a website customer",
)
def login_customer(
    payload: CustomerLogin,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> CustomerAuthResponse:
    customer = db.execute(
        select(Customer).where(Customer.email == payload.email)
    ).scalar_one_or_none()
    if not customer or not verify_password(payload.password, customer.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    if not customer.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Customer account is inactive.",
        )

    token = create_customer_token(
        customer.id,
        settings.CUSTOMER_TOKEN_SECRET,
        settings.CUSTOMER_TOKEN_TTL_HOURS,
    )
    return CustomerAuthResponse(
        access_token=token,
        customer=CustomerPublic.model_validate(customer),
    )


@router.get(
    "/auth/me",
    response_model=CustomerPublic,
    summary="Get current authenticated customer profile",
)
def get_customer_profile(
    customer: Customer = Depends(authenticate_customer),
) -> CustomerPublic:
    return CustomerPublic.model_validate(customer)


@router.patch(
    "/auth/me",
    response_model=CustomerPublic,
    summary="Update customer profile or saved shipping address",
)
def update_customer_profile(
    payload: CustomerUpdate,
    customer: Customer = Depends(authenticate_customer),
    db: Session = Depends(get_db),
) -> CustomerPublic:
    updates = payload.model_dump(exclude_unset=True)
    for field, value in updates.items():
        setattr(customer, field, value)
    db.commit()
    db.refresh(customer)
    return CustomerPublic.model_validate(customer)


# ---------------------------------------------------------------------------
# Customer Cart & Checkout (Shared Backend Business Logic with Zivva)
# ---------------------------------------------------------------------------


@router.get(
    "/cart",
    response_model=CartResponse,
    summary="Get or create the customer's active shopping cart",
)
def get_customer_cart(
    customer: Customer = Depends(authenticate_customer),
    db: Session = Depends(get_db),
) -> CartResponse:
    cart = get_or_create_active_cart(db, customer=customer)
    return build_cart_response(db, cart)


@router.post(
    "/cart/items",
    response_model=CartResponse,
    summary="Add product to customer cart using shared inventory & pricing logic",
)
def add_customer_cart_item(
    payload: CartItemAdd,
    customer: Customer = Depends(authenticate_customer),
    db: Session = Depends(get_db),
) -> CartResponse:
    cart = get_or_create_active_cart(db, customer=customer)
    updated = add_item_to_cart(
        db,
        cart=cart,
        product_id=payload.product_id,
        quantity=payload.quantity,
    )
    return build_cart_response(db, updated)


@router.patch(
    "/cart/items/{item_id}",
    response_model=CartResponse,
    summary="Update customer cart item quantity",
)
def update_customer_cart_item(
    item_id: str,
    payload: CartItemUpdate,
    customer: Customer = Depends(authenticate_customer),
    db: Session = Depends(get_db),
) -> CartResponse:
    cart = get_or_create_active_cart(db, customer=customer)
    updated = update_cart_item_quantity(
        db,
        cart=cart,
        item_id=item_id,
        quantity=payload.quantity,
    )
    return build_cart_response(db, updated)


@router.delete(
    "/cart/items/{item_id}",
    response_model=CartResponse,
    summary="Remove item from customer cart",
)
def delete_customer_cart_item(
    item_id: str,
    customer: Customer = Depends(authenticate_customer),
    db: Session = Depends(get_db),
) -> CartResponse:
    cart = get_or_create_active_cart(db, customer=customer)
    updated = update_cart_item_quantity(db, cart=cart, item_id=item_id, quantity=0)
    return build_cart_response(db, updated)


@router.post(
    "/cart/clear",
    response_model=CartResponse,
    summary="Clear all items from customer cart",
)
def clear_customer_cart(
    customer: Customer = Depends(authenticate_customer),
    db: Session = Depends(get_db),
) -> CartResponse:
    cart = get_or_create_active_cart(db, customer=customer)
    updated = clear_cart_items(db, cart)
    return build_cart_response(db, updated)


@router.post(
    "/orders/checkout",
    response_model=OrderPublic,
    status_code=status.HTTP_201_CREATED,
    summary="Checkout customer cart using the shared backend Stripe & order engine",
)
def customer_checkout(
    payload: CheckoutRequest,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    customer: Customer = Depends(authenticate_customer),
    db: Session = Depends(get_db),
    payment_gateway: PaymentGateway = Depends(get_payment_gateway),
) -> JSONResponse:
    endpoint = "POST /storefront/orders/checkout"
    clean_idem = idempotency_key.strip() if idempotency_key else None
    req_hash = compute_request_hash(payload.model_dump())

    if clean_idem:
        replay = get_idempotent_replay(
            db,
            customer_id=customer.id,
            endpoint=endpoint,
            idempotency_key=clean_idem,
            request_hash=req_hash,
        )
        if replay is not None:
            code, body = replay
            return JSONResponse(status_code=code, content=body)

    status_code, body = execute_checkout(
        db,
        payload=payload,
        payment_gateway=payment_gateway,
        customer=customer,
        ip_address=get_client_ip(request),
    )

    if clean_idem:
        save_idempotent_response(
            db,
            customer_id=customer.id,
            endpoint=endpoint,
            idempotency_key=clean_idem,
            request_hash=req_hash,
            response_status_code=status_code,
            response_body=body,
        )

    db.commit()
    return JSONResponse(status_code=status_code, content=body)


@router.post(
    "/guest-quote",
    response_model=GuestQuoteResponse,
    summary="Compute server-side pricing and stock availability for guest checkout URLs",
)
def guest_quote(
    payload: GuestQuoteRequest,
    db: Session = Depends(get_db),
) -> GuestQuoteResponse:
    return build_guest_quote(db, payload.items)


@router.post(
    "/orders/guest-checkout",
    response_model=OrderPublic,
    status_code=status.HTTP_201_CREATED,
    summary="Complete guest checkout directly without customer sign-in",
)
def guest_checkout(
    payload: GuestCheckoutRequest,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    payment_gateway: PaymentGateway = Depends(get_payment_gateway),
) -> JSONResponse:
    endpoint = "POST /storefront/orders/guest-checkout"
    clean_idem = idempotency_key.strip() if idempotency_key else None
    req_hash = compute_request_hash(payload.model_dump())
    guest_actor_key = f"guest:{compute_request_hash(payload.email)[:32]}"

    if clean_idem:
        replay = get_idempotent_replay(
            db,
            actor_key=guest_actor_key,
            endpoint=endpoint,
            idempotency_key=clean_idem,
            request_hash=req_hash,
        )
        if replay is not None:
            code, body = replay
            return JSONResponse(status_code=code, content=body)

    status_code, body = execute_guest_checkout(
        db,
        payload=payload,
        payment_gateway=payment_gateway,
        ip_address=get_client_ip(request),
    )

    if clean_idem:
        save_idempotent_response(
            db,
            actor_key=guest_actor_key,
            endpoint=endpoint,
            idempotency_key=clean_idem,
            request_hash=req_hash,
            response_status_code=status_code,
            response_body=body,
        )

    db.commit()
    return JSONResponse(status_code=status_code, content=body)


@router.get(
    "/orders",
    response_model=OrderListResponse,
    summary="List authenticated customer's website orders",
)
def list_customer_orders(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    customer: Customer = Depends(authenticate_customer),
    db: Session = Depends(get_db),
) -> OrderListResponse:
    return list_agent_orders(
        db,
        customer_id=customer.id,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/orders/{order_id}",
    response_model=OrderPublic,
    summary="Get a customer's order detail by ID or order number",
)
def get_customer_order(
    order_id: str,
    customer: Customer = Depends(authenticate_customer),
    db: Session = Depends(get_db),
) -> OrderPublic:
    order = get_agent_order_or_404(db, order_id, customer_id=customer.id)
    return OrderPublic.model_validate(order)


@router.post(
    "/orders/{order_id}/refund-request",
    response_model=OrderPublic,
    summary="Customer cancels an order by requesting a refund for store admin to issue",
)
def request_customer_refund(
    order_id: str,
    request: Request,
    payload: CustomerRefundRequest | None = None,
    customer: Customer = Depends(authenticate_customer),
    db: Session = Depends(get_db),
) -> OrderPublic:
    order = get_agent_order_or_404(db, order_id, customer_id=customer.id)
    request_order_refund(
        db,
        order,
        reason=payload.reason if payload else None,
        actor_type="customer",
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(order)
    return OrderPublic.model_validate(order)
