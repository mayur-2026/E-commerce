from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.seed import SEED_PRODUCTS


ADMIN_HEADERS = {"X-Admin-Key": "test-admin-secret"}

SHIPPING_ADDRESS = {
    "recipient_name": "Aarav Sharma",
    "line1": "221B Residency Road",
    "city": "Bengaluru",
    "state": "KA",
    "postal_code": "560001",
    "country": "IN",
}


def test_storefront_public_catalog_and_admin_seed(
    client: TestClient,
    db_session: Session,
) -> None:
    seed_resp = client.post("/api/v1/admin/products/seed", headers=ADMIN_HEADERS)
    assert seed_resp.status_code == 200
    assert seed_resp.json()["created"] == len(SEED_PRODUCTS)

    sf_resp = client.get("/api/v1/storefront/products?category=electronics")
    assert sf_resp.status_code == 200
    assert sf_resp.json()["total"] == 2

    cats_resp = client.get("/api/v1/storefront/products/categories")
    assert cats_resp.status_code == 200
    assert len(cats_resp.json()) >= 5

    detail_resp = client.get("/api/v1/storefront/products/ELEC-KB-001")
    assert detail_resp.status_code == 200
    assert detail_resp.json()["sku"] == "ELEC-KB-001"
    assert detail_resp.json()["image_url"] == "/products/keyboard.svg"


def test_shared_business_logic_across_web_customer_and_zivva_integration(
    client: TestClient,
    db_session: Session,
) -> None:
    client.post("/api/v1/admin/products/seed", headers=ADMIN_HEADERS)

    # 1. Website Customer registers, shops, and checks out via /storefront/*
    reg = client.post(
        "/api/v1/storefront/auth/register",
        json={
            "email": "aarav@example.com",
            "full_name": "Aarav Sharma",
            "password": "StrongPassword123",
        },
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]
    web_headers = {"Authorization": f"Bearer {token}"}

    # Add 1x Samsung Galaxy M35 5G (21900 cents) via Web Cart
    web_cart_resp = client.post(
        "/api/v1/storefront/cart/items",
        headers=web_headers,
        json={"product_id": "PHONE-SAM-M35", "quantity": 1},
    )
    assert web_cart_resp.status_code == 200
    web_cart = web_cart_resp.json()
    assert web_cart["channel"] == "web"
    web_pricing = web_cart["pricing"]

    web_order_resp = client.post(
        "/api/v1/storefront/orders/checkout",
        headers={**web_headers, "Idempotency-Key": "web-idem-1"},
        json={"payment_method": "pm_card_visa", "shipping_address": SHIPPING_ADDRESS},
    )
    assert web_order_resp.status_code == 201
    web_order = web_order_resp.json()
    assert web_order["channel"] == "web"
    assert web_order["status"] == "confirmed"
    assert web_order["total_cents"] == web_pricing["total_cents"]

    # Stock decreased from 22 to 21
    phone_after_web = client.get("/api/v1/storefront/products/PHONE-SAM-M35").json()
    assert phone_after_web["available_quantity"] == 21

    # 2. Zivva AI Agent connects via dedicated /integrations/zivva/* layer
    key_resp = client.post(
        "/api/v1/admin/agent-keys",
        headers=ADMIN_HEADERS,
        json={
            "name": "Zivva Store Integration",
            "per_order_limit_cents": 30000,
            "daily_limit_cents": 100000,
        },
    )
    assert key_resp.status_code == 201
    zivva_headers = {"X-API-Key": key_resp.json()["api_key"]}

    # Search "Samsung" under 250 major currency units
    search_resp = client.get(
        "/api/v1/integrations/zivva/products?q=Samsung&max_price=250",
        headers=zivva_headers,
    )
    assert search_resp.status_code == 200
    skus = {item["sku"] for item in search_resp.json()["items"]}
    assert skus == {"PHONE-SAM-M35", "PHONE-SAM-A35"}

    # Zivva adds the exact same product (PHONE-SAM-M35) and checks out
    z_cart = client.get("/api/v1/integrations/zivva/carts/active", headers=zivva_headers).json()
    z_added = client.post(
        f"/api/v1/integrations/zivva/carts/{z_cart['id']}/items",
        headers=zivva_headers,
        json={"product_id": "PHONE-SAM-M35", "quantity": 1},
    ).json()
    # Identical pricing logic between Web and Zivva!
    assert z_added["pricing"] == web_pricing

    z_order_resp = client.post(
        "/api/v1/integrations/zivva/orders/checkout",
        headers={**zivva_headers, "Idempotency-Key": "zivva-idem-1"},
        json={
            "cart_id": z_cart["id"],
            "payment_method": "pm_card_visa",
            "shipping_address": SHIPPING_ADDRESS,
            "external_reference": "zivva-session-99",
        },
    )
    assert z_order_resp.status_code == 201
    z_order = z_order_resp.json()
    assert z_order["channel"] == "zivva"
    assert z_order["external_reference"] == "zivva-session-99"
    assert z_order["total_cents"] == web_order["total_cents"]

    # Stock decreased again from 21 to 20
    phone_after_zivva = client.get("/api/v1/storefront/products/PHONE-SAM-M35").json()
    assert phone_after_zivva["available_quantity"] == 20

    # 3. Admin console sees both channels and customer stats (no password hash leaked)
    web_orders = client.get("/api/v1/admin/orders?channel=web", headers=ADMIN_HEADERS).json()
    zivva_orders = client.get("/api/v1/admin/orders?channel=zivva", headers=ADMIN_HEADERS).json()
    assert web_orders["total"] == 1
    assert zivva_orders["total"] == 1

    customers = client.get("/api/v1/admin/customers", headers=ADMIN_HEADERS).json()
    assert len(customers) == 1
    assert customers[0]["email"] == "aarav@example.com"
    assert customers[0]["order_count"] == 1
    assert customers[0]["total_spent_cents"] == web_order["total_cents"]
    assert "password_hash" not in customers[0]


def test_postgres_engine_isolates_tables_in_ecommerce_schema() -> None:
    from sqlalchemy import select
    from sqlalchemy.dialects import postgresql
    from sqlalchemy.schema import CreateTable

    from app.db.session import create_db_engine
    from app.models.product import Product

    sqlite_engine = create_db_engine("sqlite:///:memory:", db_schema="ecommerce")
    try:
        assert sqlite_engine.get_execution_options().get("schema_translate_map") is None
    finally:
        sqlite_engine.dispose()

    pg_engine = create_db_engine(
        "postgresql://postgres:pass@aws-0-ap-south-1.pooler.supabase.com:6543/postgres",
        db_schema="ecommerce",
    )
    try:
        opts = pg_engine.get_execution_options()
        schema_map = opts.get("schema_translate_map")
        assert schema_map == {None: "ecommerce"}

        dialect = postgresql.dialect()
        stmt = select(Product).where(Product.sku == "ELEC-KB-001")
        compiled = dialect.statement_compiler(
            dialect,
            stmt,
            schema_translate_map=schema_map,
        )
        assert "FROM __[SCHEMA__none].products" in compiled.string

        ddl = dialect.ddl_compiler(
            dialect,
            CreateTable(Product.__table__),
            schema_translate_map=schema_map,
        )
        assert "CREATE TABLE __[SCHEMA__none].products" in ddl.string
    finally:
        pg_engine.dispose()


def test_admin_signup_login_and_user_product_payment_management(
    client: TestClient,
    db_session: Session,
) -> None:
    # 1. Admin Signup & Login
    signup = client.post(
        "/api/v1/admin/auth/signup",
        json={
            "email": "manager@velora.com",
            "full_name": "Velora Manager",
            "password": "AdminSecretPassword123",
        },
    )
    assert signup.status_code == 201
    token = signup.json()["access_token"]
    assert token.startswith("adm_")

    login = client.post(
        "/api/v1/admin/auth/login",
        json={"email": "manager@velora.com", "password": "AdminSecretPassword123"},
    )
    assert login.status_code == 200
    adm_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    me = client.get("/api/v1/admin/auth/me", headers=adm_headers)
    assert me.status_code == 200
    assert me.json()["email"] == "manager@velora.com"

    # 2. Admin creates & deletes an unreferenced product
    prod_resp = client.post(
        "/api/v1/admin/products",
        headers=adm_headers,
        json={
            "sku": "TEMP-PROD-001",
            "name": "Temp Test Product",
            "category": "accessories",
            "price_cents": 1999,
            "stock_quantity": 5,
        },
    )
    assert prod_resp.status_code == 201
    temp_id = prod_resp.json()["id"]

    all_prods = client.get("/api/v1/admin/products", headers=adm_headers)
    assert all_prods.status_code == 200
    assert all_prods.json()["total"] == 1

    del_prod = client.delete(f"/api/v1/admin/products/{temp_id}", headers=adm_headers)
    assert del_prod.status_code == 200
    assert "deleted" in del_prod.json()["message"].lower()

    # 3. Admin creates, suspends, and removes a user without orders
    cust_resp = client.post(
        "/api/v1/admin/customers",
        headers=adm_headers,
        json={
            "email": "user1@velora.com",
            "full_name": "User One",
            "password": "UserPass123",
            "phone": "+919876543210",
        },
    )
    assert cust_resp.status_code == 201
    cust_id = cust_resp.json()["id"]

    susp = client.patch(
        f"/api/v1/admin/customers/{cust_id}",
        headers=adm_headers,
        json={"is_active": False},
    )
    assert susp.status_code == 200
    assert susp.json()["is_active"] is False

    del_cust = client.delete(f"/api/v1/admin/customers/{cust_id}", headers=adm_headers)
    assert del_cust.status_code == 200

    # 4. Admin updates order fulfillment & issues refund with restock
    client.post("/api/v1/admin/products/seed", headers=adm_headers)
    reg = client.post(
        "/api/v1/storefront/auth/register",
        json={
            "email": "buyer@velora.com",
            "full_name": "Buyer Two",
            "password": "BuyerPassword123",
        },
    )
    buyer_headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    client.post(
        "/api/v1/storefront/cart/items",
        headers=buyer_headers,
        json={"product_id": "ELEC-KB-001", "quantity": 2},
    )
    order = client.post(
        "/api/v1/storefront/orders/checkout",
        headers={**buyer_headers, "Idempotency-Key": "buyer-ord-1"},
        json={"payment_method": "pm_card_visa", "shipping_address": SHIPPING_ADDRESS},
    ).json()
    assert order["status"] == "confirmed"
    assert order["payment_status"] == "paid"

    shipped = client.patch(
        f"/api/v1/admin/orders/{order['id']}",
        headers=adm_headers,
        json={"status": "shipped"},
    )
    assert shipped.status_code == 200
    assert shipped.json()["status"] == "shipped"

    refunded = client.post(
        f"/api/v1/admin/orders/{order['id']}/refund",
        headers=adm_headers,
        json={"reason": "Customer requested cancellation", "restock": True},
    )
    assert refunded.status_code == 200
    assert refunded.json()["payment_status"] == "refunded"
    assert refunded.json()["status"] == "cancelled"
    assert refunded.json()["refund_status"] == "completed"

    kb_after = client.get("/api/v1/storefront/products/ELEC-KB-001").json()
    assert kb_after["available_quantity"] == 25

    pay_cfg = client.get("/api/v1/storefront/payment-config")
    assert pay_cfg.status_code == 200
    assert "stripe_publishable_key" in pay_cfg.json()
    assert "sk_test_" not in str(pay_cfg.json())


def test_customer_refund_request_is_issued_by_admin(
    client: TestClient,
    db_session: Session,
) -> None:
    client.post("/api/v1/admin/products/seed", headers=ADMIN_HEADERS)
    buyer = client.post(
        "/api/v1/storefront/auth/register",
        json={
            "email": "refund-buyer@velora.com",
            "full_name": "Refund Buyer",
            "password": "BuyerPassword123",
        },
    )
    buyer_headers = {"Authorization": f"Bearer {buyer.json()['access_token']}"}
    other = client.post(
        "/api/v1/storefront/auth/register",
        json={
            "email": "other-buyer@velora.com",
            "full_name": "Other Buyer",
            "password": "BuyerPassword123",
        },
    )
    other_headers = {"Authorization": f"Bearer {other.json()['access_token']}"}

    client.post(
        "/api/v1/storefront/cart/items",
        headers=buyer_headers,
        json={"product_id": "ELEC-KB-001", "quantity": 1},
    )
    order = client.post(
        "/api/v1/storefront/orders/checkout",
        headers={**buyer_headers, "Idempotency-Key": "refund-req-1"},
        json={"payment_method": "pm_card_visa", "shipping_address": SHIPPING_ADDRESS},
    ).json()
    assert order["payment_status"] == "paid"
    assert order["refund_status"] == "none"

    requested = client.post(
        f"/api/v1/storefront/orders/{order['id']}/refund-request",
        headers=buyer_headers,
        json={"reason": "Ordered the wrong item"},
    )
    assert requested.status_code == 200
    body = requested.json()
    assert body["refund_status"] == "requested"
    assert body["refund_reason"] == "Ordered the wrong item"
    assert body["payment_status"] == "paid"
    assert body["status"] == "confirmed"

    duplicate = client.post(
        f"/api/v1/storefront/orders/{order['id']}/refund-request",
        headers=buyer_headers,
        json={"reason": "Again"},
    )
    assert duplicate.status_code == 409

    stranger = client.post(
        f"/api/v1/storefront/orders/{order['id']}/refund-request",
        headers=other_headers,
        json={"reason": "Not my order"},
    )
    assert stranger.status_code == 404

    listed = client.get("/api/v1/admin/orders?limit=100", headers=ADMIN_HEADERS)
    assert listed.status_code == 200
    match = next(item for item in listed.json()["items"] if item["id"] == order["id"])
    assert match["refund_status"] == "requested"
    assert match["refund_reason"] == "Ordered the wrong item"

    issued = client.post(
        f"/api/v1/admin/orders/{order['id']}/refund",
        headers=ADMIN_HEADERS,
        json={"reason": "Ordered the wrong item", "restock": True},
    )
    assert issued.status_code == 200
    assert issued.json()["payment_status"] == "refunded"
    assert issued.json()["status"] == "cancelled"
    assert issued.json()["refund_status"] == "completed"

    after = client.get("/api/v1/storefront/orders", headers=buyer_headers)
    saved = next(item for item in after.json()["items"] if item["id"] == order["id"])
    assert saved["refund_status"] == "completed"
    assert saved["payment_status"] == "refunded"


def test_guest_checkout_url_quote_order_idempotency_and_decline_rollback(
    client: TestClient,
    db_session: Session,
) -> None:
    client.post("/api/v1/admin/products/seed", headers=ADMIN_HEADERS)

    prod = client.get("/api/v1/storefront/products/PHONE-SAM-M35").json()
    initial_available = prod["available_quantity"]

    # 1. Guest quote accepts product UUID or SKU without auth
    quote_resp = client.post(
        "/api/v1/storefront/guest-quote",
        json={"items": [{"product_id": prod["id"], "quantity": 2}]},
    )
    assert quote_resp.status_code == 200
    quote = quote_resp.json()
    assert len(quote["items"]) == 1
    assert quote["items"][0]["sku"] == "PHONE-SAM-M35"
    assert quote["pricing"]["subtotal_cents"] == prod["price_cents"] * 2
    expected_total = quote["pricing"]["total_cents"]

    # 2. Declined guest checkout releases reserved stock cleanly
    declined = client.post(
        "/api/v1/storefront/orders/guest-checkout",
        headers={"Idempotency-Key": "guest-decline-1"},
        json={
            "items": [{"product_id": prod["id"], "quantity": 2}],
            "email": "guest.declined@example.com",
            "payment_method": "pm_card_chargeDeclined",
            "shipping_address": SHIPPING_ADDRESS,
        },
    )
    assert declined.status_code == 402
    after_decline = client.get(f"/api/v1/storefront/products/{prod['id']}").json()
    assert after_decline["available_quantity"] == initial_available
    assert after_decline["reserved_quantity"] == 0

    # 3. Successful guest checkout deducts inventory and replays idempotently
    payload = {
        "items": [{"product_id": prod["id"], "quantity": 2}],
        "email": "Guest.Buyer@Example.com",
        "phone": "+1 555 010 9988",
        "payment_method": "pm_card_visa",
        "shipping_address": SHIPPING_ADDRESS,
    }
    created = client.post(
        "/api/v1/storefront/orders/guest-checkout",
        headers={"Idempotency-Key": "guest-ok-1"},
        json=payload,
    )
    assert created.status_code == 201
    order = created.json()
    assert order["channel"] == "web"
    assert order["customer_id"] is None
    assert order["guest_email"] == "guest.buyer@example.com"
    assert order["status"] == "confirmed"
    assert order["payment_status"] == "paid"
    assert order["total_cents"] == expected_total
    assert order["shipping_address"]["phone"] == "+1 555 010 9988"

    replay = client.post(
        "/api/v1/storefront/orders/guest-checkout",
        headers={"Idempotency-Key": "guest-ok-1"},
        json=payload,
    )
    assert replay.status_code == 201
    assert replay.json()["id"] == order["id"]

    after_purchase = client.get(f"/api/v1/storefront/products/{prod['id']}").json()
    assert after_purchase["available_quantity"] == initial_available - 2
    assert after_purchase["reserved_quantity"] == 0

    # 4. Guest order is visible in Store Admin
    admin_orders = client.get("/api/v1/admin/orders?limit=50", headers=ADMIN_HEADERS)
    assert admin_orders.status_code == 200
    assert any(o["id"] == order["id"] and o["guest_email"] == "guest.buyer@example.com" for o in admin_orders.json()["items"])

