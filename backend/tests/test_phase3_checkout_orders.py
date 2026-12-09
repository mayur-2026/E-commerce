import json
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.seed import seed_catalog
from app.models.order import Order, OrderItem


ADMIN_HEADERS = {"X-Admin-Key": "test-admin-secret"}

SHIPPING_ADDRESS = {
    "recipient_name": "Zivva Lab Buyer",
    "line1": "100 Agent Way",
    "city": "San Francisco",
    "state": "CA",
    "postal_code": "94107",
    "country": "US",
}


def _issue_agent_key(
    client: TestClient,
    *,
    name: str = "Zivva Phase 3 Agent",
    scopes: list[str] | None = None,
    per_order_limit_cents: int = 50000,
    daily_limit_cents: int = 100000,
    allowed_categories: list[str] | None = None,
    require_approval_above_limit: bool = False,
) -> tuple[str, str]:
    payload = {
        "name": name,
        "per_order_limit_cents": per_order_limit_cents,
        "daily_limit_cents": daily_limit_cents,
        "allowed_categories": allowed_categories,
        "require_approval_above_limit": require_approval_above_limit,
    }
    if scopes is not None:
        payload["scopes"] = scopes
    resp = client.post("/api/v1/admin/agent-keys", headers=ADMIN_HEADERS, json=payload)
    assert resp.status_code == 201
    data = resp.json()
    return data["api_key"], data["key"]["id"]


def test_end_to_end_autonomous_purchase_and_idempotency(
    client: TestClient,
    db_session: Session,
) -> None:
    seed_catalog(db_session)
    raw_key, _ = _issue_agent_key(client)
    other_key, _ = _issue_agent_key(client, name="Other Zivva")
    headers = {"X-API-Key": raw_key}

    # 1. Discover product
    prod = client.get("/api/v1/products/ELEC-KB-001", headers=headers).json()
    initial_stock = prod["available_quantity"]
    assert initial_stock == 25

    # 2. Add 2x keyboard to active cart
    cart = client.get("/api/v1/carts/active", headers=headers).json()
    cart_id = cart["id"]
    added = client.post(
        f"/api/v1/carts/{cart_id}/items",
        headers=headers,
        json={"product_id": "ELEC-KB-001", "quantity": 2},
    )
    assert added.status_code == 200
    expected_total = added.json()["pricing"]["total_cents"]

    # 3. Missing Idempotency-Key is rejected
    no_idem = client.post(
        "/api/v1/orders/checkout",
        headers=headers,
        json={"cart_id": cart_id, "shipping_address": SHIPPING_ADDRESS},
    )
    assert no_idem.status_code == 400

    # 4. Checkout with Idempotency-Key
    checkout_payload = {
        "cart_id": cart_id,
        "payment_method": "pm_card_visa",
        "shipping_address": SHIPPING_ADDRESS,
        "notes": "Autonomous test purchase",
    }
    checkout_headers = {**headers, "Idempotency-Key": "zivva-checkout-001"}
    order_resp = client.post(
        "/api/v1/orders/checkout",
        headers=checkout_headers,
        json=checkout_payload,
    )
    assert order_resp.status_code == 201
    order = order_resp.json()
    assert order["status"] == "confirmed"
    assert order["payment_status"] == "paid"
    assert order["approval_status"] == "not_required"
    assert order["total_cents"] == expected_total
    assert order["stripe_payment_intent_id"].startswith("pi_")
    assert len(order["items"]) == 1
    assert order["items"][0]["quantity"] == 2

    # 5. Inventory deducted atomically
    prod_after = client.get("/api/v1/products/ELEC-KB-001", headers=headers).json()
    assert prod_after["stock_quantity"] == initial_stock - 2
    assert prod_after["reserved_quantity"] == 0
    assert prod_after["available_quantity"] == initial_stock - 2

    # 6. Idempotent retry returns exact same order without double-charging or double-deducting
    replay_resp = client.post(
        "/api/v1/orders/checkout",
        headers=checkout_headers,
        json=checkout_payload,
    )
    assert replay_resp.status_code == 201
    assert replay_resp.json()["id"] == order["id"]
    prod_after_replay = client.get("/api/v1/products/ELEC-KB-001", headers=headers).json()
    assert prod_after_replay["available_quantity"] == initial_stock - 2

    # Reusing same Idempotency-Key with different payload returns 409
    mismatch_resp = client.post(
        "/api/v1/orders/checkout",
        headers=checkout_headers,
        json={**checkout_payload, "notes": "Tampered retry"},
    )
    assert mismatch_resp.status_code == 409

    # 7. Order management: history, detail by order_number, and payment verification status
    history = client.get("/api/v1/orders", headers=headers)
    assert history.status_code == 200
    assert history.json()["total"] == 1

    detail = client.get(f"/api/v1/orders/{order['order_number']}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["id"] == order["id"]

    pay_status = client.get(f"/api/v1/orders/{order['id']}/payment-status", headers=headers)
    assert pay_status.status_code == 200
    assert pay_status.json()["payment_verified"] is True
    assert pay_status.json()["payment_status"] == "paid"

    # Cross-agent isolation
    other_get = client.get(
        f"/api/v1/orders/{order['id']}",
        headers={"X-API-Key": other_key},
    )
    assert other_get.status_code == 404


def test_payment_decline_releases_inventory(client: TestClient, db_session: Session) -> None:
    seed_catalog(db_session)
    raw_key, _ = _issue_agent_key(client)
    headers = {"X-API-Key": raw_key}

    cart_id = client.get("/api/v1/carts/active", headers=headers).json()["id"]
    client.post(
        f"/api/v1/carts/{cart_id}/items",
        headers=headers,
        json={"product_id": "OFFICE-NB-004", "quantity": 3},
    )

    declined = client.post(
        "/api/v1/orders/checkout",
        headers={**headers, "Idempotency-Key": "declined-1"},
        json={
            "cart_id": cart_id,
            "payment_method": "pm_card_chargeDeclined",
            "shipping_address": SHIPPING_ADDRESS,
        },
    )
    assert declined.status_code == 402
    assert declined.json()["payment_status"] == "failed"

    # Stock remains intact (60) and reserved_quantity == 0
    prod = client.get("/api/v1/products/OFFICE-NB-004", headers=headers).json()
    assert prod["stock_quantity"] == 60
    assert prod["reserved_quantity"] == 0
    assert prod["available_quantity"] == 60


def test_policy_blocks_and_optional_human_approval_workflow(
    client: TestClient,
    db_session: Session,
) -> None:
    seed_catalog(db_session)

    # Case A: Strict key (require_approval_above_limit=False) blocks disallowed category
    strict_key, _ = _issue_agent_key(
        client,
        name="Strict Zivva",
        per_order_limit_cents=50000,
        daily_limit_cents=100000,
        allowed_categories=["office"],
        require_approval_above_limit=False,
    )
    strict_headers = {"X-API-Key": strict_key}
    strict_cart = client.get("/api/v1/carts/active", headers=strict_headers).json()["id"]
    client.post(
        f"/api/v1/carts/{strict_cart}/items",
        headers=strict_headers,
        json={"product_id": "ELEC-KB-001", "quantity": 1},
    )
    blocked = client.post(
        "/api/v1/orders/checkout",
        headers={**strict_headers, "Idempotency-Key": "strict-blocked"},
        json={"cart_id": strict_cart, "shipping_address": SHIPPING_ADDRESS},
    )
    assert blocked.status_code == 403

    # Case B: Key with optional human approval holds out-of-limit order in pending_approval
    approval_key, _ = _issue_agent_key(
        client,
        name="Approval Zivva",
        per_order_limit_cents=5000,
        daily_limit_cents=50000,
        allowed_categories=["office", "electronics"],
        require_approval_above_limit=True,
    )
    app_headers = {"X-API-Key": approval_key}

    # Order 1 (over 5000 per_order_limit): approve flow
    cart1 = client.get("/api/v1/carts/active", headers=app_headers).json()["id"]
    client.post(
        f"/api/v1/carts/{cart1}/items",
        headers=app_headers,
        json={"product_id": "ELEC-MS-002", "quantity": 1},
    )
    pending1 = client.post(
        "/api/v1/orders/checkout",
        headers={**app_headers, "Idempotency-Key": "pending-1"},
        json={"cart_id": cart1, "shipping_address": SHIPPING_ADDRESS},
    )
    assert pending1.status_code == 201
    p1 = pending1.json()
    assert p1["status"] == "pending_approval"
    assert p1["approval_status"] == "pending"
    assert p1["payment_status"] == "unpaid"

    # Inventory is reserved (18 stock, 1 reserved, 17 available)
    mouse_mid = client.get("/api/v1/products/ELEC-MS-002", headers=app_headers).json()
    assert mouse_mid["stock_quantity"] == 18
    assert mouse_mid["reserved_quantity"] == 1
    assert mouse_mid["available_quantity"] == 17

    # Admin lists pending approvals and approves Order 1
    queue = client.get(
        "/api/v1/admin/orders?approval_status=pending",
        headers=ADMIN_HEADERS,
    )
    assert queue.status_code == 200
    assert queue.json()["total"] == 1

    approved = client.post(
        f"/api/v1/admin/orders/{p1['id']}/approve",
        headers=ADMIN_HEADERS,
        json={"payment_method": "pm_card_visa"},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "confirmed"
    assert approved.json()["payment_status"] == "paid"
    assert approved.json()["approval_status"] == "approved"

    mouse_after = client.get("/api/v1/products/ELEC-MS-002", headers=app_headers).json()
    assert mouse_after["stock_quantity"] == 17
    assert mouse_after["reserved_quantity"] == 0

    # Order 2 (over limit): reject flow releases reserved stock
    cart2 = client.get("/api/v1/carts/active", headers=app_headers).json()["id"]
    client.post(
        f"/api/v1/carts/{cart2}/items",
        headers=app_headers,
        json={"product_id": "ELEC-MS-002", "quantity": 2},
    )
    pending2 = client.post(
        "/api/v1/orders/checkout",
        headers={**app_headers, "Idempotency-Key": "pending-2"},
        json={"cart_id": cart2, "shipping_address": SHIPPING_ADDRESS},
    )
    assert pending2.status_code == 201
    p2_id = pending2.json()["id"]

    rejected = client.post(
        f"/api/v1/admin/orders/{p2_id}/reject",
        headers=ADMIN_HEADERS,
        json={"reason": "Exceeds budget for accessories"},
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"
    assert rejected.json()["approval_status"] == "rejected"

    mouse_final = client.get("/api/v1/products/ELEC-MS-002", headers=app_headers).json()
    assert mouse_final["stock_quantity"] == 17
    assert mouse_final["reserved_quantity"] == 0
    assert mouse_final["available_quantity"] == 17


def test_stripe_webhook_signature_and_reconciliation(
    client: TestClient,
    db_session: Session,
) -> None:
    seed_catalog(db_session)
    _, key_id = _issue_agent_key(client)
    prod = client.get(
        "/api/v1/products/OFFICE-NB-004",
        headers={"X-API-Key": _issue_agent_key(client, name="Reader")[0]},
    ).json()

    # Create a pending_payment order directly in DB to simulate async webhook confirmation
    order = Order(
        order_number="ORD-WEBHOOK-001",
        agent_key_id=key_id,
        status="pending_payment",
        payment_status="unpaid",
        approval_status="not_required",
        subtotal_cents=2450,
        tax_cents=196,
        shipping_cents=599,
        total_cents=3245,
        currency="usd",
        stripe_payment_intent_id="pi_webhook_test_123",
    )
    db_session.add(order)
    db_session.flush()
    db_session.add(
        OrderItem(
            order_id=order.id,
            product_id=prod["id"],
            product_name=prod["name"],
            product_sku=prod["sku"],
            category=prod["category"],
            quantity=1,
            unit_price_cents=2450,
            line_total_cents=2450,
        )
    )
    db_session.commit()

    # Invalid signature rejected
    bad_sig = client.post(
        "/api/v1/webhooks/stripe",
        headers={"Stripe-Signature": "t=123,v1=invalid"},
        content=b"{}",
    )
    assert bad_sig.status_code == 400

    # Valid event reconciled
    mock_event = {
        "type": "payment_intent.succeeded",
        "data": {"object": {"id": "pi_webhook_test_123"}},
    }
    with patch("stripe.Webhook.construct_event", return_value=mock_event):
        ok = client.post(
            "/api/v1/webhooks/stripe",
            headers={"Stripe-Signature": "t=123,v1=valid"},
            content=json.dumps(mock_event).encode("utf-8"),
        )
    assert ok.status_code == 200
    db_session.refresh(order)
    assert order.status == "confirmed"
    assert order.payment_status == "paid"


def test_stripe_test_mode_gateway_handles_success_card_error_verify_and_refund() -> None:
    from types import SimpleNamespace
    import stripe
    from app.services.payments import StripeTestModeGateway

    gw = StripeTestModeGateway("sk_test_mock_only")

    # 1. Success create_and_confirm_payment
    mock_intent = SimpleNamespace(
        id="pi_live_test_001",
        status="succeeded",
        amount=9900,
        currency="usd",
        last_payment_error=None,
    )
    with patch.object(gw._client.payment_intents, "create", return_value=mock_intent):
        res = gw.create_and_confirm_payment(
            amount_cents=9900,
            currency="usd",
            payment_method="pm_card_visa",
            order_number="ORD-1",
            idempotency_key="idem-1",
        )
    assert res.status == "succeeded"
    assert res.payment_intent_id == "pi_live_test_001"

    # 2. CardError with error.payment_intent = None does not crash
    card_err = stripe.CardError(message="Your card was declined.", param="number", code="card_declined")
    card_err.error = SimpleNamespace(payment_intent=None)
    with patch.object(gw._client.payment_intents, "create", side_effect=card_err):
        declined = gw.create_and_confirm_payment(
            amount_cents=9900,
            currency="usd",
            payment_method="pm_card_chargeDeclined",
            order_number="ORD-2",
            idempotency_key="idem-2",
        )
    assert declined.status == "failed"
    assert declined.payment_intent_id.startswith("pi_err_")

    # 3. Verify payment + refund
    verify_intent = SimpleNamespace(
        id="pi_live_test_001",
        status="succeeded",
        amount=9900,
        amount_received=9900,
        currency="usd",
    )
    with patch.object(gw._client.payment_intents, "retrieve", return_value=verify_intent):
        v = gw.verify_payment(
            payment_intent_id="pi_live_test_001",
            expected_amount_cents=9900,
            expected_currency="usd",
        )
    assert v.verified is True

    with patch.object(gw._client.refunds, "create", return_value=SimpleNamespace(id="re_1")):
        assert gw.refund_payment(payment_intent_id="pi_live_test_001") is True
