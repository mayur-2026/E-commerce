from datetime import datetime, timezone
import uuid

from fastapi import HTTPException, status
from sqlalchemy import desc, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.models.agent import AgentApiKey
from app.models.cart import Cart
from app.models.customer import Customer
from app.models.order import Order, OrderItem
from app.models.product import Inventory, Product
from app.schemas.cart import CartPricingSummary
from app.schemas.order import (
    CheckoutRequest,
    GuestCheckoutRequest,
    GuestQuoteItem,
    GuestQuoteLineItem,
    GuestQuoteResponse,
    OrderListResponse,
    OrderPaymentStatusResponse,
    OrderPublic,
)
from app.services.cart import calculate_pricing, get_or_create_active_cart, get_owned_cart_or_404
from app.services.payments import PaymentGateway
from app.services.policy import evaluate_purchase_policy, record_audit_event


def _generate_order_number() -> str:
    date_part = datetime.now(timezone.utc).strftime("%Y%m%d")
    suffix = uuid.uuid4().hex[:6].upper()
    return f"ORD-{date_part}-{suffix}"


def _load_order(db: Session, order_id: str) -> Order | None:
    return (
        db.execute(
            select(Order).options(joinedload(Order.items)).where(Order.id == order_id)
        )
        .unique()
        .scalar_one_or_none()
    )


def _reserve_order_inventory(db: Session, cart: Cart) -> list[tuple[Inventory, int]]:
    reservations: list[tuple[Inventory, int]] = []
    for ci in cart.items:
        product = ci.product
        if not product or not product.is_active or not product.inventory:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Product '{ci.product_id}' is unavailable.",
            )
        inv = product.inventory
        if inv.available_quantity < ci.quantity:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Insufficient inventory for '{product.name}' ({product.sku}): "
                    f"requested {ci.quantity}, available {inv.available_quantity}."
                ),
            )
        inv.reserved_quantity += ci.quantity
        reservations.append((inv, ci.quantity))
    db.flush()
    return reservations


def _commit_reserved_inventory(order: Order, db: Session) -> None:
    for item in order.items:
        inv = db.execute(
            select(Inventory).where(Inventory.product_id == item.product_id)
        ).scalar_one()
        inv.stock_quantity = max(0, inv.stock_quantity - item.quantity)
        inv.reserved_quantity = max(0, inv.reserved_quantity - item.quantity)


def _release_reserved_inventory(order: Order, db: Session) -> None:
    for item in order.items:
        inv = db.execute(
            select(Inventory).where(Inventory.product_id == item.product_id)
        ).scalar_one_or_none()
        if inv:
            inv.reserved_quantity = max(0, inv.reserved_quantity - item.quantity)


def execute_checkout(
    db: Session,
    *,
    payload: CheckoutRequest,
    payment_gateway: PaymentGateway,
    agent_key: AgentApiKey | None = None,
    customer: Customer | None = None,
    ip_address: str | None = None,
) -> tuple[int, dict]:
    """Single shared checkout business logic for both Web Customers and Zivva AI Agent.

    Returns (http_status_code, json_body_dict).
    """
    if (agent_key is None) == (customer is None):
        raise ValueError("Provide exactly one of agent_key or customer.")

    channel = "zivva" if agent_key is not None else "web"
    actor_type = "agent" if agent_key is not None else "customer"
    agent_key_id = agent_key.id if agent_key is not None else None
    customer_id = customer.id if customer is not None else None

    if payload.cart_id:
        cart = get_owned_cart_or_404(
            db,
            payload.cart_id,
            agent_key_id=agent_key_id,
            customer_id=customer_id,
        )
    else:
        cart = get_or_create_active_cart(db, agent_key=agent_key, customer=customer)

    if cart.status != "active":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cart '{cart.id}' is in status '{cart.status}' and cannot be checked out.",
        )

    if not cart.items:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot checkout an empty cart.",
        )

    # Server-side price & category extraction (shared across web and zivva)
    subtotal_cents = 0
    item_count = 0
    categories: list[str] = []
    line_snapshots: list[dict] = []

    for ci in cart.items:
        product = ci.product
        if not product or not product.is_active:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Product '{ci.product_id}' is no longer active.",
            )
        unit_price = product.price_cents
        line_total = unit_price * ci.quantity
        subtotal_cents += line_total
        item_count += ci.quantity
        categories.append(product.category)
        line_snapshots.append(
            {
                "product_id": product.id,
                "product_name": product.name,
                "product_sku": product.sku,
                "category": product.category,
                "quantity": ci.quantity,
                "unit_price_cents": unit_price,
                "line_total_cents": line_total,
            }
        )

    pricing = calculate_pricing(subtotal_cents, item_count, cart.currency)

    requires_approval = False
    approval_reason: str | None = None

    if agent_key is not None:
        decision = evaluate_purchase_policy(
            db,
            agent_key,
            order_total_cents=pricing.total_cents,
            item_categories=categories,
        )
        if not decision.allowed and not decision.requires_approval:
            record_audit_event(
                db,
                action="order.checkout.policy_denied",
                outcome="denied",
                actor_type="agent",
                agent_key_id=agent_key.id,
                resource_type="cart",
                resource_id=cart.id,
                details={"reason": decision.reason, "total_cents": pricing.total_cents},
                ip_address=ip_address,
            )
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Purchase blocked by agent policy: {decision.reason}",
            )
        requires_approval = decision.requires_approval
        approval_reason = decision.reason if decision.requires_approval else None

    # Reserve inventory atomically before payment or approval hold
    _reserve_order_inventory(db, cart)

    order = Order(
        order_number=_generate_order_number(),
        channel=channel,
        customer_id=customer_id,
        agent_key_id=agent_key_id,
        cart_id=cart.id,
        external_reference=payload.external_reference,
        status="pending_approval" if requires_approval else "pending_payment",
        payment_status="unpaid",
        approval_status="pending" if requires_approval else "not_required",
        approval_reason=approval_reason,
        subtotal_cents=pricing.subtotal_cents,
        tax_cents=pricing.tax_cents,
        shipping_cents=pricing.shipping_cents,
        total_cents=pricing.total_cents,
        currency=pricing.currency,
        shipping_address=payload.shipping_address.model_dump(),
        notes=payload.notes,
    )
    db.add(order)
    db.flush()

    for snap in line_snapshots:
        db.add(OrderItem(order_id=order.id, **snap))

    cart.status = "checked_out"
    db.flush()

    if requires_approval:
        record_audit_event(
            db,
            action="order.pending_approval",
            outcome="success",
            actor_type=actor_type,
            agent_key_id=agent_key_id,
            customer_id=customer_id,
            resource_type="order",
            resource_id=order.id,
            details={
                "order_number": order.order_number,
                "channel": channel,
                "reason": approval_reason,
                "total_cents": order.total_cents,
            },
            ip_address=ip_address,
        )
        loaded_pending = _load_order(db, order.id)
        assert loaded_pending is not None
        return status.HTTP_201_CREATED, OrderPublic.model_validate(loaded_pending).model_dump(
            mode="json"
        )

    # Backend-owned Stripe Test Mode payment execution + verification
    return _finalize_order_payment(
        db,
        order=order,
        payment_gateway=payment_gateway,
        payment_method=payload.payment_method,
        channel=channel,
        actor_type=actor_type,
        agent_key_id=agent_key_id,
        customer_id=customer_id,
        ip_address=ip_address,
    )


def _finalize_order_payment(
    db: Session,
    *,
    order: Order,
    payment_gateway: PaymentGateway,
    payment_method: str,
    channel: str,
    actor_type: str,
    agent_key_id: str | None = None,
    customer_id: str | None = None,
    ip_address: str | None = None,
) -> tuple[int, dict]:
    """Run Stripe Test Mode payment, verify settlement, and commit or release inventory."""
    attempt = payment_gateway.create_and_confirm_payment(
        amount_cents=order.total_cents,
        currency=order.currency,
        payment_method=payment_method,
        order_number=order.order_number,
        idempotency_key=f"checkout_{order.id}",
    )
    order.stripe_payment_intent_id = attempt.payment_intent_id

    if attempt.status != "succeeded":
        loaded_failed = _load_order(db, order.id)
        assert loaded_failed is not None
        _release_reserved_inventory(loaded_failed, db)
        order.status = "failed"
        order.payment_status = "requires_action" if attempt.status == "requires_action" else "failed"
        record_audit_event(
            db,
            action="order.payment_failed",
            outcome="error",
            actor_type=actor_type,
            agent_key_id=agent_key_id,
            customer_id=customer_id,
            resource_type="order",
            resource_id=order.id,
            details={
                "order_number": order.order_number,
                "channel": channel,
                "payment_intent_id": attempt.payment_intent_id,
                "reason": attempt.failure_reason,
            },
            ip_address=ip_address,
        )
        return status.HTTP_402_PAYMENT_REQUIRED, {
            "detail": attempt.failure_reason or "Payment authorization failed.",
            "order_id": order.id,
            "order_number": order.order_number,
            "payment_status": order.payment_status,
        }

    verification = payment_gateway.verify_payment(
        payment_intent_id=attempt.payment_intent_id,
        expected_amount_cents=order.total_cents,
        expected_currency=order.currency,
    )
    if not verification.verified:
        loaded_unverified = _load_order(db, order.id)
        assert loaded_unverified is not None
        _release_reserved_inventory(loaded_unverified, db)
        order.status = "failed"
        order.payment_status = "failed"
        record_audit_event(
            db,
            action="order.payment_verification_failed",
            outcome="error",
            actor_type=actor_type,
            agent_key_id=agent_key_id,
            customer_id=customer_id,
            resource_type="order",
            resource_id=order.id,
            details={
                "payment_intent_id": attempt.payment_intent_id,
                "channel": channel,
                "reason": verification.failure_reason,
            },
            ip_address=ip_address,
        )
        return status.HTTP_402_PAYMENT_REQUIRED, {
            "detail": verification.failure_reason or "Server-side payment verification failed.",
            "order_id": order.id,
            "order_number": order.order_number,
            "payment_status": order.payment_status,
        }

    loaded_order = _load_order(db, order.id)
    assert loaded_order is not None
    _commit_reserved_inventory(loaded_order, db)
    loaded_order.status = "confirmed"
    loaded_order.payment_status = "paid"

    record_audit_event(
        db,
        action="order.confirmed",
        outcome="success",
        actor_type=actor_type,
        agent_key_id=agent_key_id,
        customer_id=customer_id,
        resource_type="order",
        resource_id=loaded_order.id,
        details={
            "order_number": loaded_order.order_number,
            "channel": channel,
            "total_cents": loaded_order.total_cents,
            "payment_intent_id": loaded_order.stripe_payment_intent_id,
        },
        ip_address=ip_address,
    )
    return status.HTTP_201_CREATED, OrderPublic.model_validate(loaded_order).model_dump(mode="json")


def _resolve_guest_items(
    db: Session,
    items: list[GuestQuoteItem],
) -> tuple[list[tuple[Product, int]], list[GuestQuoteLineItem], list[dict], CartPricingSummary]:
    """Resolve products by ID or SKU, validate availability, and compute shared pricing."""
    merged_quantities: dict[str, int] = {}
    resolved_products: dict[str, Product] = {}

    for entry in items:
        ref = entry.product_id.strip()
        product = (
            db.execute(
                select(Product)
                .options(joinedload(Product.inventory))
                .where(or_(Product.id == ref, Product.sku == ref))
            )
            .unique()
            .scalar_one_or_none()
        )
        if not product or not product.is_active or not product.inventory:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Product '{entry.product_id}' was not found or is unavailable.",
            )
        resolved_products[product.id] = product
        merged_quantities[product.id] = merged_quantities.get(product.id, 0) + entry.quantity

    quote_lines: list[GuestQuoteLineItem] = []
    line_snapshots: list[dict] = []
    product_qty_pairs: list[tuple[Product, int]] = []
    subtotal_cents = 0
    item_count = 0
    currency = "usd"

    for product_id, qty in merged_quantities.items():
        product = resolved_products[product_id]
        inv = product.inventory
        assert inv is not None
        unit_price = product.price_cents
        line_total = unit_price * qty
        subtotal_cents += line_total
        item_count += qty
        currency = product.currency or "usd"
        product_qty_pairs.append((product, qty))
        quote_lines.append(
            GuestQuoteLineItem(
                product_id=product.id,
                sku=product.sku,
                product_name=product.name,
                category=product.category,
                image_url=product.image_url,
                quantity=qty,
                unit_price_cents=unit_price,
                line_total_cents=line_total,
                available_quantity=inv.available_quantity,
                in_stock=product.is_active and inv.available_quantity >= qty,
            )
        )
        line_snapshots.append(
            {
                "product_id": product.id,
                "product_name": product.name,
                "product_sku": product.sku,
                "category": product.category,
                "quantity": qty,
                "unit_price_cents": unit_price,
                "line_total_cents": line_total,
            }
        )

    pricing = calculate_pricing(subtotal_cents, item_count, currency)
    return product_qty_pairs, quote_lines, line_snapshots, pricing


def build_guest_quote(db: Session, items: list[GuestQuoteItem]) -> GuestQuoteResponse:
    """Compute a live server-side quote for direct guest checkout URLs."""
    _, quote_lines, _, pricing = _resolve_guest_items(db, items)
    return GuestQuoteResponse(items=quote_lines, pricing=pricing)


def execute_guest_checkout(
    db: Session,
    *,
    payload: GuestCheckoutRequest,
    payment_gateway: PaymentGateway,
    ip_address: str | None = None,
) -> tuple[int, dict]:
    """Guest checkout via shared backend pricing, inventory, and Stripe payment engine."""
    product_qty_pairs, _, line_snapshots, pricing = _resolve_guest_items(db, payload.items)

    for product, qty in product_qty_pairs:
        inv = product.inventory
        assert inv is not None
        if inv.available_quantity < qty:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Insufficient inventory for '{product.name}' ({product.sku}): "
                    f"requested {qty}, available {inv.available_quantity}."
                ),
            )
        inv.reserved_quantity += qty
    db.flush()

    shipping_data = payload.shipping_address.model_dump()
    if payload.phone and payload.phone.strip():
        shipping_data["phone"] = payload.phone.strip()

    order = Order(
        order_number=_generate_order_number(),
        channel="web",
        customer_id=None,
        guest_email=payload.email,
        agent_key_id=None,
        cart_id=None,
        external_reference=payload.external_reference,
        status="pending_payment",
        payment_status="unpaid",
        approval_status="not_required",
        approval_reason=None,
        subtotal_cents=pricing.subtotal_cents,
        tax_cents=pricing.tax_cents,
        shipping_cents=pricing.shipping_cents,
        total_cents=pricing.total_cents,
        currency=pricing.currency,
        shipping_address=shipping_data,
        notes=payload.notes,
    )
    db.add(order)
    db.flush()

    for snap in line_snapshots:
        db.add(OrderItem(order_id=order.id, **snap))
    db.flush()

    return _finalize_order_payment(
        db,
        order=order,
        payment_gateway=payment_gateway,
        payment_method=payload.payment_method,
        channel="web",
        actor_type="guest",
        ip_address=ip_address,
    )


def execute_autonomous_checkout(
    db: Session,
    *,
    agent_key: AgentApiKey,
    payload: CheckoutRequest,
    payment_gateway: PaymentGateway,
    ip_address: str | None = None,
) -> tuple[int, dict]:
    """Convenience wrapper for Zivva channel checkout using the shared checkout engine."""
    return execute_checkout(
        db,
        payload=payload,
        payment_gateway=payment_gateway,
        agent_key=agent_key,
        ip_address=ip_address,
    )


def list_agent_orders(
    db: Session,
    *,
    agent_key_id: str | None = None,
    customer_id: str | None = None,
    channel_filter: str | None = None,
    status_filter: str | None = None,
    approval_status_filter: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> OrderListResponse:
    stmt = select(Order).options(joinedload(Order.items))
    if agent_key_id is not None:
        stmt = stmt.where(Order.agent_key_id == agent_key_id)
    if customer_id is not None:
        stmt = stmt.where(Order.customer_id == customer_id)
    if channel_filter:
        stmt = stmt.where(Order.channel == channel_filter)
    if status_filter:
        stmt = stmt.where(Order.status == status_filter)
    if approval_status_filter:
        stmt = stmt.where(Order.approval_status == approval_status_filter)

    count_stmt = select(func.count()).select_from(
        select(Order.id)
        .where(*stmt._where_criteria)
        .subquery()
    )
    total = int(db.execute(count_stmt).scalar_one() or 0)

    rows = (
        db.execute(stmt.order_by(desc(Order.created_at)).limit(limit).offset(offset))
        .unique()
        .scalars()
        .all()
    )
    return OrderListResponse(
        items=[OrderPublic.model_validate(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


def get_agent_order_or_404(
    db: Session,
    order_ref: str,
    agent_key_id: str | None = None,
    *,
    customer_id: str | None = None,
) -> Order:
    order = (
        db.execute(
            select(Order)
            .options(joinedload(Order.items))
            .where((Order.id == order_ref) | (Order.order_number == order_ref))
        )
        .unique()
        .scalar_one_or_none()
    )
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    if agent_key_id is not None and order.agent_key_id != agent_key_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    if customer_id is not None and order.customer_id != customer_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    return order


def request_order_refund(
    db: Session,
    order: Order,
    *,
    reason: str | None,
    actor_type: str,
    ip_address: str | None,
) -> Order:
    """Record a cancellation and refund request. The store admin issues the refund."""
    if order.payment_status != "paid":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only paid orders can be submitted for a refund.",
        )
    if order.status in {"cancelled", "failed"} or order.refund_status == "completed":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This order can no longer be submitted for a refund.",
        )
    if order.refund_status == "requested":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A refund request for this order is already waiting for the store.",
        )

    cleaned = reason.strip() if reason else ""
    order.refund_status = "requested"
    order.refund_reason = cleaned or "Customer requested a cancellation and refund."
    record_audit_event(
        db,
        action="order.refund_requested",
        actor_type=actor_type,
        agent_key_id=order.agent_key_id,
        customer_id=order.customer_id,
        resource_type="order",
        resource_id=order.id,
        details={
            "order_number": order.order_number,
            "reason": order.refund_reason,
        },
        ip_address=ip_address,
    )
    return order


def get_order_payment_status(
    order: Order,
    payment_gateway: PaymentGateway,
) -> OrderPaymentStatusResponse:
    verified = False
    if order.stripe_payment_intent_id and order.payment_status == "paid":
        res = payment_gateway.verify_payment(
            payment_intent_id=order.stripe_payment_intent_id,
            expected_amount_cents=order.total_cents,
            expected_currency=order.currency,
        )
        verified = res.verified

    return OrderPaymentStatusResponse(
        order_id=order.id,
        order_number=order.order_number,
        order_status=order.status,
        payment_status=order.payment_status,
        approval_status=order.approval_status,
        payment_verified=verified,
        stripe_payment_intent_id=order.stripe_payment_intent_id,
        total_cents=order.total_cents,
        currency=order.currency,
    )


def approve_pending_order(
    db: Session,
    *,
    order_id: str,
    payment_method: str,
    payment_gateway: PaymentGateway,
    ip_address: str | None = None,
) -> Order:
    order = _load_order(db, order_id)
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    if order.status != "pending_approval" or order.approval_status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Order '{order.order_number}' is not awaiting human approval.",
        )

    attempt = payment_gateway.create_and_confirm_payment(
        amount_cents=order.total_cents,
        currency=order.currency,
        payment_method=payment_method,
        order_number=order.order_number,
        idempotency_key=f"approve_{order.id}",
    )
    order.stripe_payment_intent_id = attempt.payment_intent_id

    if attempt.status != "succeeded":
        _release_reserved_inventory(order, db)
        order.status = "failed"
        order.payment_status = "failed"
        order.approval_status = "approved"
        record_audit_event(
            db,
            action="admin.order.approved_payment_failed",
            outcome="error",
            actor_type="admin",
            agent_key_id=order.agent_key_id,
            customer_id=order.customer_id,
            resource_type="order",
            resource_id=order.id,
            details={"reason": attempt.failure_reason},
            ip_address=ip_address,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail=attempt.failure_reason or "Payment failed during order approval.",
        )

    verification = payment_gateway.verify_payment(
        payment_intent_id=attempt.payment_intent_id,
        expected_amount_cents=order.total_cents,
        expected_currency=order.currency,
    )
    if not verification.verified:
        _release_reserved_inventory(order, db)
        order.status = "failed"
        order.payment_status = "failed"
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail=verification.failure_reason or "Payment verification failed.",
        )

    _commit_reserved_inventory(order, db)
    order.approval_status = "approved"
    order.status = "confirmed"
    order.payment_status = "paid"

    record_audit_event(
        db,
        action="admin.order.approved",
        outcome="success",
        actor_type="admin",
        agent_key_id=order.agent_key_id,
        customer_id=order.customer_id,
        resource_type="order",
        resource_id=order.id,
        details={
            "order_number": order.order_number,
            "payment_intent_id": order.stripe_payment_intent_id,
        },
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(order)
    return order


def reject_pending_order(
    db: Session,
    *,
    order_id: str,
    reason: str | None = None,
    ip_address: str | None = None,
) -> Order:
    order = _load_order(db, order_id)
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
    if order.status != "pending_approval" or order.approval_status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Order '{order.order_number}' is not awaiting human approval.",
        )

    _release_reserved_inventory(order, db)
    order.approval_status = "rejected"
    order.status = "rejected"
    if reason:
        order.approval_reason = f"{order.approval_reason or ''} | Rejected: {reason}".strip(" |")

    record_audit_event(
        db,
        action="admin.order.rejected",
        outcome="success",
        actor_type="admin",
        agent_key_id=order.agent_key_id,
        customer_id=order.customer_id,
        resource_type="order",
        resource_id=order.id,
        details={"order_number": order.order_number, "reason": reason},
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(order)
    return order
