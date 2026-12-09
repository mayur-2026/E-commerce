from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.seed import seed_catalog


ADMIN_HEADERS = {"X-Admin-Key": "test-admin-secret"}


def _issue_agent_key(
    client: TestClient,
    *,
    name: str = "Zivva Phase 2 Agent",
    scopes: list[str] | None = None,
    per_order_limit_cents: int = 25000,
    daily_limit_cents: int = 100000,
    allowed_categories: list[str] | None = None,
    require_approval_above_limit: bool = False,
) -> str:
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
    return resp.json()["api_key"]


def test_product_discovery_filters_and_scopes(client: TestClient, db_session: Session) -> None:
    seed_catalog(db_session)

    # Scope enforcement: key without products:read gets 403
    no_read_key = _issue_agent_key(client, name="No Products Read", scopes=["cart:read"])
    denied = client.get("/api/v1/products", headers={"X-API-Key": no_read_key})
    assert denied.status_code == 403

    agent_key = _issue_agent_key(client)
    headers = {"X-API-Key": agent_key}

    # Search by keyword
    search_resp = client.get("/api/v1/products?q=keyboard", headers=headers)
    assert search_resp.status_code == 200
    items = search_resp.json()["items"]
    assert len(items) == 1
    assert items[0]["sku"] == "ELEC-KB-001"
    assert items[0]["available_quantity"] == 25
    assert items[0]["in_stock"] is True

    # Filter by category & in_stock_only (home mug has stock 0)
    home_all = client.get("/api/v1/products?category=home", headers=headers)
    assert home_all.status_code == 200
    assert home_all.json()["total"] == 1
    assert home_all.json()["items"][0]["in_stock"] is False

    home_in_stock = client.get(
        "/api/v1/products?category=home&in_stock_only=true",
        headers=headers,
    )
    assert home_in_stock.status_code == 200
    assert home_in_stock.json()["total"] == 0

    # Price range & sort
    cheap = client.get(
        "/api/v1/products?max_price_cents=3000&sort_by=price_asc",
        headers=headers,
    )
    assert cheap.status_code == 200
    prices = [item["price_cents"] for item in cheap.json()["items"]]
    assert prices == sorted(prices)
    assert all(p <= 3000 for p in prices)

    # Categories summary
    cats = client.get("/api/v1/products/categories", headers=headers)
    assert cats.status_code == 200
    cat_map = {c["category"]: c for c in cats.json()}
    assert cat_map["home"]["product_count"] == 1
    assert cat_map["home"]["in_stock_count"] == 0

    # Lookup by SKU and by ID
    by_sku = client.get("/api/v1/products/ELEC-KB-001", headers=headers)
    assert by_sku.status_code == 200
    product_id = by_sku.json()["id"]
    by_id = client.get(f"/api/v1/products/{product_id}", headers=headers)
    assert by_id.status_code == 200
    assert by_id.json()["sku"] == "ELEC-KB-001"


def test_admin_product_creation_and_inventory_update(
    client: TestClient,
    db_session: Session,
) -> None:
    created = client.post(
        "/api/v1/admin/products",
        headers=ADMIN_HEADERS,
        json={
            "sku": "OFFICE-LAMP-009",
            "name": "LED Task Desk Lamp",
            "description": "Dimmable aluminum LED desk lamp.",
            "category": "Office",
            "price_cents": 4500,
            "stock_quantity": 12,
        },
    )
    assert created.status_code == 201
    prod = created.json()
    assert prod["category"] == "office"
    assert prod["available_quantity"] == 12

    inv_upd = client.patch(
        f"/api/v1/admin/products/{prod['id']}/inventory",
        headers=ADMIN_HEADERS,
        json={"stock_quantity": 30},
    )
    assert inv_upd.status_code == 200
    assert inv_upd.json()["available_quantity"] == 30


def test_cart_management_pricing_and_stock_validation(
    client: TestClient,
    db_session: Session,
) -> None:
    seed_catalog(db_session)
    agent_key = _issue_agent_key(client)
    other_key = _issue_agent_key(client, name="Other Agent")
    headers = {"X-API-Key": agent_key}

    # Get or create active cart
    cart_resp = client.get("/api/v1/carts/active", headers=headers)
    assert cart_resp.status_code == 200
    cart_id = cart_resp.json()["id"]
    assert cart_resp.json()["pricing"]["total_cents"] == 0

    # Add 1x Pilot G2 Pens (1699 cents, < 5000 free shipping threshold -> shipping 599)
    add_pens = client.post(
        f"/api/v1/carts/{cart_id}/items",
        headers=headers,
        json={"product_id": "OFFICE-PEN-005", "quantity": 1},
    )
    assert add_pens.status_code == 200
    pricing_small = add_pens.json()["pricing"]
    assert pricing_small["subtotal_cents"] == 1699
    assert pricing_small["shipping_cents"] == 599
    assert pricing_small["tax_cents"] == (1699 * 800 + 5000) // 10000
    assert pricing_small["total_cents"] == (
        pricing_small["subtotal_cents"]
        + pricing_small["tax_cents"]
        + pricing_small["shipping_cents"]
    )

    # Adding out-of-stock mug fails with 409
    oos = client.post(
        f"/api/v1/carts/{cart_id}/items",
        headers=headers,
        json={"product_id": "HOME-MUG-008", "quantity": 1},
    )
    assert oos.status_code == 409

    # Adding Keychron keyboard (9900 cents) qualifies for free shipping (>= 5000)
    add_kb = client.post(
        f"/api/v1/carts/{cart_id}/items",
        headers=headers,
        json={"product_id": "ELEC-KB-001", "quantity": 1},
    )
    assert add_kb.status_code == 200
    assert add_kb.json()["pricing"]["shipping_cents"] == 0
    assert add_kb.json()["pricing"]["item_count"] == 2

    # Cross-agent isolation: other agent cannot read this cart
    cross_get = client.get(
        f"/api/v1/carts/{cart_id}",
        headers={"X-API-Key": other_key},
    )
    assert cross_get.status_code == 404

    # Update item quantity and delete item
    pen_item_id = next(
        item["id"] for item in add_kb.json()["items"] if item["sku"] == "OFFICE-PEN-005"
    )
    upd = client.patch(
        f"/api/v1/carts/{cart_id}/items/{pen_item_id}",
        headers=headers,
        json={"quantity": 3},
    )
    assert upd.status_code == 200
    assert upd.json()["pricing"]["item_count"] == 4

    # Excessive quantity fails with 409
    too_many = client.patch(
        f"/api/v1/carts/{cart_id}/items/{pen_item_id}",
        headers=headers,
        json={"quantity": 99},
    )
    assert too_many.status_code == 409

    # Remove item via DELETE
    removed = client.delete(
        f"/api/v1/carts/{cart_id}/items/{pen_item_id}",
        headers=headers,
    )
    assert removed.status_code == 200
    assert len(removed.json()["items"]) == 1


def test_cart_policy_precheck_and_idempotency(
    client: TestClient,
    db_session: Session,
) -> None:
    seed_catalog(db_session)
    restricted_key = _issue_agent_key(
        client,
        name="Office Only Zivva",
        per_order_limit_cents=6000,
        daily_limit_cents=10000,
        allowed_categories=["office"],
        require_approval_above_limit=True,
    )
    headers = {"X-API-Key": restricted_key}

    cart_id = client.post("/api/v1/carts", headers=headers).json()["id"]

    # Idempotency check on add item: same key + same body must NOT add twice
    idem_headers = {**headers, "Idempotency-Key": "add-notebook-req-1"}
    first_add = client.post(
        f"/api/v1/carts/{cart_id}/items",
        headers=idem_headers,
        json={"product_id": "OFFICE-NB-004", "quantity": 1},
    )
    assert first_add.status_code == 200
    assert first_add.json()["pricing"]["item_count"] == 1

    replay_add = client.post(
        f"/api/v1/carts/{cart_id}/items",
        headers=idem_headers,
        json={"product_id": "OFFICE-NB-004", "quantity": 1},
    )
    assert replay_add.status_code == 200
    assert replay_add.json()["pricing"]["item_count"] == 1

    # Reusing same Idempotency-Key with a different payload returns 409
    mismatch_add = client.post(
        f"/api/v1/carts/{cart_id}/items",
        headers=idem_headers,
        json={"product_id": "OFFICE-NB-004", "quantity": 2},
    )
    assert mismatch_add.status_code == 409

    # Quote passes policy for 1x office notebook (2450 + tax + 599 shipping < 6000)
    quote_ok = client.post(
        f"/api/v1/carts/{cart_id}/quote",
        headers={**headers, "Idempotency-Key": "quote-1"},
    )
    assert quote_ok.status_code == 200
    assert quote_ok.json()["policy_check"]["allowed"] is True
    assert quote_ok.json()["ready_for_checkout"] is True

    # Adding electronics item triggers disallowed category + over limit -> requires_approval=True
    add_elec = client.post(
        f"/api/v1/carts/{cart_id}/items",
        headers=headers,
        json={"product_id": "ELEC-KB-001", "quantity": 1},
    )
    assert add_elec.status_code == 200
    policy = add_elec.json()["policy_check"]
    assert policy["allowed"] is False
    assert policy["requires_approval"] is True
    assert "electronics" in policy["reason"].lower()
