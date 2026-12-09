from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models.agent import AgentApiKey
from app.models.cart import Cart, CartItem
from app.models.customer import Customer
from app.models.product import Product
from app.schemas.cart import (
    CartItemResponse,
    CartPolicyCheckResponse,
    CartPricingSummary,
    CartQuoteResponse,
    CartResponse,
)
from app.services.policy import evaluate_purchase_policy, get_agent_daily_spend_cents

TAX_RATE_BPS = 800  # 8.00%
FREE_SHIPPING_THRESHOLD_CENTS = 5000
FLAT_SHIPPING_CENTS = 599


def calculate_pricing(subtotal_cents: int, item_count: int, currency: str = "usd") -> CartPricingSummary:
    """Shared pricing rule used identically by both Website Customers and Zivva."""
    if item_count == 0 or subtotal_cents == 0:
        return CartPricingSummary(
            subtotal_cents=0,
            tax_cents=0,
            shipping_cents=0,
            total_cents=0,
            currency=currency,
            item_count=0,
        )
    tax_cents = (subtotal_cents * TAX_RATE_BPS + 5000) // 10000
    shipping_cents = 0 if subtotal_cents >= FREE_SHIPPING_THRESHOLD_CENTS else FLAT_SHIPPING_CENTS
    total_cents = subtotal_cents + tax_cents + shipping_cents
    return CartPricingSummary(
        subtotal_cents=subtotal_cents,
        tax_cents=tax_cents,
        shipping_cents=shipping_cents,
        total_cents=total_cents,
        currency=currency,
        item_count=item_count,
    )


def load_cart_with_items(db: Session, cart_id: str) -> Cart | None:
    return (
        db.execute(
            select(Cart)
            .options(
                joinedload(Cart.items)
                .joinedload(CartItem.product)
                .joinedload(Product.inventory)
            )
            .where(Cart.id == cart_id)
        )
        .unique()
        .scalar_one_or_none()
    )


def get_or_create_active_cart(
    db: Session,
    agent_key: AgentApiKey | None = None,
    *,
    customer: Customer | None = None,
) -> Cart:
    if (agent_key is None) == (customer is None):
        raise ValueError("Provide exactly one of agent_key or customer.")

    stmt = (
        select(Cart)
        .options(
            joinedload(Cart.items)
            .joinedload(CartItem.product)
            .joinedload(Product.inventory)
        )
        .where(Cart.status == "active")
        .order_by(Cart.created_at.desc())
    )
    if agent_key is not None:
        stmt = stmt.where(Cart.agent_key_id == agent_key.id)
    else:
        assert customer is not None
        stmt = stmt.where(Cart.customer_id == customer.id)

    cart = db.execute(stmt).unique().scalars().first()
    if cart:
        return cart

    cart = Cart(
        channel="zivva" if agent_key is not None else "web",
        agent_key_id=agent_key.id if agent_key is not None else None,
        customer_id=customer.id if customer is not None else None,
        status="active",
        currency="usd",
    )
    db.add(cart)
    db.commit()
    loaded = load_cart_with_items(db, cart.id)
    assert loaded is not None
    return loaded


def get_owned_cart_or_404(
    db: Session,
    cart_id: str,
    agent_key_id: str | None = None,
    *,
    customer_id: str | None = None,
) -> Cart:
    cart = load_cart_with_items(db, cart_id)
    if not cart:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cart not found.")
    if agent_key_id is not None and cart.agent_key_id != agent_key_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cart not found.")
    if customer_id is not None and cart.customer_id != customer_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cart not found.")
    return cart


def add_item_to_cart(
    db: Session,
    *,
    cart: Cart,
    product_id: str,
    quantity: int,
) -> Cart:
    if cart.status != "active":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot modify cart in status '{cart.status}'.",
        )

    product = db.execute(
        select(Product)
        .options(joinedload(Product.inventory))
        .where((Product.id == product_id) | (Product.sku == product_id))
    ).scalar_one_or_none()
    if not product or not product.is_active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found or inactive.")

    available = product.inventory.available_quantity if product.inventory else 0
    existing_item = next((item for item in cart.items if item.product_id == product.id), None)
    desired_quantity = quantity + (existing_item.quantity if existing_item else 0)

    if desired_quantity > available:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Insufficient inventory for '{product.name}' ({product.sku}): "
                f"requested {desired_quantity}, available {available}."
            ),
        )

    if existing_item:
        existing_item.quantity = desired_quantity
        existing_item.unit_price_cents = product.price_cents
    else:
        db.add(
            CartItem(
                cart_id=cart.id,
                product_id=product.id,
                quantity=desired_quantity,
                unit_price_cents=product.price_cents,
            )
        )

    db.commit()
    reloaded = load_cart_with_items(db, cart.id)
    assert reloaded is not None
    return reloaded


def update_cart_item_quantity(
    db: Session,
    *,
    cart: Cart,
    item_id: str,
    quantity: int,
) -> Cart:
    if cart.status != "active":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot modify cart in status '{cart.status}'.",
        )

    item = next((ci for ci in cart.items if ci.id == item_id), None)
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cart item not found.")

    if quantity == 0:
        db.delete(item)
        db.commit()
        reloaded = load_cart_with_items(db, cart.id)
        assert reloaded is not None
        return reloaded

    product = item.product
    if not product or not product.is_active:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Product is no longer active.")

    available = product.inventory.available_quantity if product.inventory else 0
    if quantity > available:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Insufficient inventory for '{product.name}' ({product.sku}): "
                f"requested {quantity}, available {available}."
            ),
        )

    item.quantity = quantity
    item.unit_price_cents = product.price_cents
    db.commit()
    reloaded = load_cart_with_items(db, cart.id)
    assert reloaded is not None
    return reloaded


def clear_cart_items(db: Session, cart: Cart) -> Cart:
    if cart.status != "active":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot modify cart in status '{cart.status}'.",
        )
    for item in list(cart.items):
        db.delete(item)
    db.commit()
    reloaded = load_cart_with_items(db, cart.id)
    assert reloaded is not None
    return reloaded


def build_cart_response(
    db: Session,
    cart: Cart,
    agent_key: AgentApiKey | None = None,
) -> CartResponse:
    items_out: list[CartItemResponse] = []
    subtotal_cents = 0
    item_count = 0
    categories: list[str] = []

    for ci in cart.items:
        product = ci.product
        unit_price = product.price_cents if cart.status == "active" and product else ci.unit_price_cents
        line_total = unit_price * ci.quantity
        available = product.inventory.available_quantity if product and product.inventory else 0
        in_stock = bool(product and product.is_active and available >= ci.quantity)

        subtotal_cents += line_total
        item_count += ci.quantity
        if product:
            categories.append(product.category)

        items_out.append(
            CartItemResponse(
                id=ci.id,
                product_id=ci.product_id,
                sku=product.sku if product else "UNKNOWN",
                product_name=product.name if product else "Unknown Product",
                category=product.category if product else "unknown",
                quantity=ci.quantity,
                unit_price_cents=unit_price,
                line_total_cents=line_total,
                available_quantity=available,
                in_stock=in_stock,
            )
        )

    pricing = calculate_pricing(subtotal_cents, item_count, cart.currency)

    if agent_key is None:
        policy_out = CartPolicyCheckResponse(
            allowed=True,
            requires_approval=False,
            reason=None,
            per_order_limit_cents=0,
            daily_limit_cents=0,
            spent_today_cents=0,
            remaining_daily_limit_cents=0,
            allowed_categories=None,
        )
    else:
        spent_today = get_agent_daily_spend_cents(db, agent_key.id)
        remaining_daily = max(0, agent_key.daily_limit_cents - spent_today)
        if item_count == 0:
            policy_out = CartPolicyCheckResponse(
                allowed=True,
                requires_approval=False,
                reason=None,
                per_order_limit_cents=agent_key.per_order_limit_cents,
                daily_limit_cents=agent_key.daily_limit_cents,
                spent_today_cents=spent_today,
                remaining_daily_limit_cents=remaining_daily,
                allowed_categories=agent_key.allowed_categories,
            )
        else:
            decision = evaluate_purchase_policy(
                db,
                agent_key,
                order_total_cents=pricing.total_cents,
                item_categories=categories,
            )
            policy_out = CartPolicyCheckResponse(
                allowed=decision.allowed,
                requires_approval=decision.requires_approval,
                reason=decision.reason,
                per_order_limit_cents=agent_key.per_order_limit_cents,
                daily_limit_cents=agent_key.daily_limit_cents,
                spent_today_cents=spent_today,
                remaining_daily_limit_cents=remaining_daily,
                allowed_categories=agent_key.allowed_categories,
            )

    return CartResponse(
        id=cart.id,
        channel=cart.channel,
        customer_id=cart.customer_id,
        agent_key_id=cart.agent_key_id,
        status=cart.status,
        currency=cart.currency,
        items=items_out,
        pricing=pricing,
        policy_check=policy_out,
        created_at=cart.created_at,
        updated_at=cart.updated_at,
    )


def build_cart_quote(
    db: Session,
    cart: Cart,
    agent_key: AgentApiKey | None = None,
) -> CartQuoteResponse:
    cart_view = build_cart_response(db, cart, agent_key)
    issues: list[str] = []

    if not cart_view.items:
        issues.append("Cart is empty.")

    for item in cart_view.items:
        if not item.in_stock:
            issues.append(
                f"Insufficient stock for {item.sku} ({item.product_name}): "
                f"requested {item.quantity}, available {item.available_quantity}."
            )

    inventory_ok = len(issues) == 0
    ready = inventory_ok and (cart_view.policy_check.allowed or cart_view.policy_check.requires_approval)

    return CartQuoteResponse(
        cart_id=cart_view.id,
        pricing=cart_view.pricing,
        policy_check=cart_view.policy_check,
        inventory_ok=inventory_ok,
        inventory_issues=issues,
        ready_for_checkout=ready,
    )
