from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.seed import seed_catalog


ADMIN_HEADERS = {"X-Admin-Key": "test-admin-secret"}


def _issue_zivva_key(client: TestClient) -> str:
    resp = client.post(
        "/api/v1/admin/agent-keys",
        headers=ADMIN_HEADERS,
        json={
            "name": "Zivva MCP Test",
            "per_order_limit_cents": 50000,
            "daily_limit_cents": 100000,
        },
    )
    assert resp.status_code == 201
    return resp.json()["api_key"]


def test_mcp_discovery_and_readonly_tools_without_token(
    client: TestClient,
    db_session: Session,
) -> None:
    seed_catalog(db_session)

    init = client.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2025-03-26", "capabilities": {}},
        },
    )
    assert init.status_code == 200
    assert init.json()["result"]["serverInfo"]["name"] == "velora-ecommerce-mcp"
    session_id = init.headers.get("Mcp-Session-Id")
    assert session_id

    notif = client.post(
        "/mcp",
        headers={"Mcp-Session-Id": session_id},
        json={"jsonrpc": "2.0", "method": "notifications/initialized"},
    )
    assert notif.status_code == 202

    listed = client.post(
        "/mcp",
        headers={"Mcp-Session-Id": session_id},
        json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
    )
    assert listed.status_code == 200
    tool_names = {t["name"] for t in listed.json()["result"]["tools"]}
    assert tool_names == {
        "search_products",
        "get_product_details",
        "check_availability",
        "get_quote",
        "place_order",
        "get_transaction_status",
    }

    search = client.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "search_products",
                "arguments": {"query": "Samsung", "max_price": 250},
            },
        },
    )
    assert search.status_code == 200
    structured = search.json()["result"]["structuredContent"]
    skus = {p["sku"] for p in structured["products"]}
    assert skus == {"PHONE-SAM-M35", "PHONE-SAM-A35"}

    details = client.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "get_product_details",
                "arguments": {"product_id": "PHONE-SAM-M35"},
            },
        },
    )
    assert details.json()["result"]["structuredContent"]["product"]["sku"] == "PHONE-SAM-M35"

    avail = client.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {
                "name": "check_availability",
                "arguments": {"item_id": "PHONE-SAM-M35", "item_type": "product"},
            },
        },
    )
    assert avail.json()["result"]["structuredContent"]["available"] is True
    assert avail.json()["result"]["structuredContent"]["remaining"] == 22


def test_mcp_auth_and_transactional_quote_order_status(
    client: TestClient,
    db_session: Session,
) -> None:
    seed_catalog(db_session)
    api_key = _issue_zivva_key(client)

    bad_auth = client.post(
        "/mcp",
        headers={"Authorization": "Bearer wrong_key"},
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
    )
    assert bad_auth.status_code == 401

    unauthed_quote = client.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "get_quote",
                "arguments": {"item_id": "PHONE-SAM-M35", "quantity": 1},
            },
        },
    )
    assert unauthed_quote.status_code == 401

    headers = {"Authorization": f"Bearer {api_key}"}

    quote_resp = client.post(
        "/mcp",
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "get_quote",
                "arguments": {"item_id": "PHONE-SAM-M35", "item_type": "product", "quantity": 1},
            },
        },
    )
    assert quote_resp.status_code == 200
    quote = quote_resp.json()["result"]["structuredContent"]
    assert quote["contract_version"] == "zivva.mcp.transaction.v1"
    assert quote["available"] is True
    assert quote["unit_amount"] == 21900
    quote_id = quote["quote_id"]

    order_req = {
        "jsonrpc": "2.0",
        "id": 4,
        "method": "tools/call",
        "params": {
            "name": "place_order",
            "arguments": {"quote_id": quote_id, "idempotency_key": "mcp-idem-001"},
        },
    }
    order_resp = client.post("/mcp", headers=headers, json=order_req)
    assert order_resp.status_code == 200
    order = order_resp.json()["result"]["structuredContent"]
    assert order["contract_version"] == "zivva.mcp.transaction.v1"
    assert order["status"] == "confirmed"
    assert order["total_amount"] == quote["total_amount"]

    replay_resp = client.post("/mcp", headers=headers, json=order_req)
    assert replay_resp.status_code == 200
    assert replay_resp.json()["result"]["structuredContent"]["provider_transaction_id"] == order["provider_transaction_id"]

    prod = client.get("/api/v1/storefront/products/PHONE-SAM-M35").json()
    assert prod["available_quantity"] == 21

    status_resp = client.post(
        "/mcp",
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {
                "name": "get_transaction_status",
                "arguments": {"provider_transaction_id": order["provider_transaction_id"]},
            },
        },
    )
    assert status_resp.status_code == 200
    tx = status_resp.json()["result"]["structuredContent"]
    assert tx["found"] is True
    assert tx["status"] == "confirmed"


def test_well_known_zivva_and_root_openapi_on_backend(client: TestClient) -> None:
    wk = client.get("/.well-known/zivva.json")
    assert wk.status_code == 200
    data = wk.json()
    assert data["site_id"] == "site_yiYj6y7cxDQIOpt_"
    assert data["verification"] == "zvc_D2viHEgOCwLPb1jSz8u50W62Q9ATOrPp"
    assert data["openapi"] == "https://e-commerce-6clj.onrender.com:443/openapi.json"
    assert data["mcp"] == "/mcp"

    spec = client.get("/openapi.json")
    assert spec.status_code == 200
    assert "paths" in spec.json()

