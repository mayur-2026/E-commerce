"""Stateless Streamable HTTP MCP server mounted at /mcp for Zivva integration.

Delegates every operation to the shared backend services (Catalog, Cart,
Policy Guardrails, Stripe Test Mode Checkout, and Orders).
"""

from datetime import datetime, timedelta, timezone
import json
from typing import Any
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.config import Settings, get_settings
from app.core.deps import authenticate_agent_key, get_client_ip, get_db, get_payment_gateway
from app.core.security import AgentScope
from app.models.agent import AgentApiKey
from app.models.cart import Cart
from app.models.product import Product
from app.schemas.order import CheckoutRequest, ShippingAddress
from app.services.cart import (
    add_item_to_cart,
    build_cart_quote,
    get_owned_cart_or_404,
)
from app.services.catalog import search_products, to_product_public
from app.services.idempotency import (
    compute_request_hash,
    get_idempotent_replay,
    save_idempotent_response,
)
from app.services.orders import (
    execute_checkout,
    get_agent_order_or_404,
)
from app.services.payments import PaymentGateway

router = APIRouter(tags=["mcp"])

MCP_PROTOCOL_VERSION = "2025-03-26"
TRANSACTION_CONTRACT_VERSION = "zivva.mcp.transaction.v1"

DEFAULT_MCP_SHIPPING_ADDRESS = ShippingAddress(
    recipient_name="Zivva Autonomous Order",
    line1="Agent Integration Fulfillment",
    city="Bengaluru",
    state="KA",
    postal_code="560001",
    country="IN",
)

MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "search_products",
        "description": "Search products in the Velora catalog by keyword, category, or max price.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "category": {"type": "string"},
                "max_price": {"type": "number"},
                "in_stock_only": {"type": "boolean"},
            },
            "required": [],
        },
    },
    {
        "name": "get_product_details",
        "description": "Get full product pricing, stock, description, and specifications by ID or SKU.",
        "inputSchema": {
            "type": "object",
            "properties": {"product_id": {"type": "string"}},
            "required": ["product_id"],
        },
    },
    {
        "name": "check_availability",
        "description": "Check real-time stock availability for a product by ID or SKU.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "item_id": {"type": "string"},
                "item_type": {"type": "string"},
                "event_id": {"type": "string"},
            },
            "required": [],
        },
    },
    {
        "name": "get_quote",
        "description": "Create a server-verified price and inventory quote for a product purchase.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "item_id": {"type": "string"},
                "item_type": {"type": "string"},
                "quantity": {"type": "integer", "minimum": 1},
                "provider_id": {"type": "string"},
            },
            "required": ["item_id"],
        },
    },
    {
        "name": "place_order",
        "description": "Place a persistent order from a quote_id with idempotency protection.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "quote_id": {"type": "string"},
                "idempotency_key": {"type": "string"},
                "payment_method": {"type": "string"},
                "shipping_address": {"type": "object"},
            },
            "required": ["quote_id", "idempotency_key"],
        },
    },
    {
        "name": "get_transaction_status",
        "description": "Retrieve order status, payment status, and totals by order ID or order number.",
        "inputSchema": {
            "type": "object",
            "properties": {"provider_transaction_id": {"type": "string"}},
            "required": ["provider_transaction_id"],
        },
    },
]


def _jsonrpc_ok(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _jsonrpc_error(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def _tool_result(payload: dict[str, Any], is_error: bool = False) -> dict[str, Any]:
    return {
        "content": [{"type": "text", "text": json.dumps(payload)}],
        "structuredContent": payload,
        "isError": is_error,
    }


def _optional_agent_key(
    request: Request,
    x_api_key: str | None,
    authorization: str | None,
    db: Session,
    settings: Settings,
) -> AgentApiKey | None:
    if not x_api_key and not (authorization and authorization.lower().startswith("bearer ")):
        return None
    return authenticate_agent_key(
        request=request,
        x_api_key=x_api_key,
        authorization=authorization,
        db=db,
        settings=settings,
    )


def _require_agent_for_tool(
    agent_key: AgentApiKey | None,
    required_scope: AgentScope,
) -> AgentApiKey:
    if agent_key is None:
        raise PermissionError("Authentication required for this MCP tool.")
    if str(required_scope) not in set(agent_key.scopes or []):
        raise PermissionError(f"Missing required scope: {required_scope}")
    return agent_key


def _product_to_mcp_dict(prod_public) -> dict[str, Any]:
    return {
        "id": prod_public.sku,
        "product_id": prod_public.id,
        "sku": prod_public.sku,
        "title": prod_public.name,
        "name": prod_public.name,
        "description": prod_public.description,
        "category": prod_public.category,
        "price": prod_public.price_amount,
        "price_cents": prod_public.price_cents,
        "currency": prod_public.currency.upper(),
        "stock": prod_public.available_quantity,
        "available_quantity": prod_public.available_quantity,
        "in_stock": prod_public.in_stock,
        "image_url": prod_public.image_url,
        "attributes": prod_public.attributes,
    }


def _execute_tool(
    tool_name: str,
    arguments: dict[str, Any],
    *,
    agent_key: AgentApiKey | None,
    db: Session,
    payment_gateway: PaymentGateway,
    ip_address: str | None,
) -> dict[str, Any]:
    if tool_name == "search_products":
        raw_query = str(arguments.get("query") or "").strip()
        q = None if raw_query in {"", "*"} else raw_query
        category = arguments.get("category")
        max_price = arguments.get("max_price")
        in_stock_only = bool(arguments.get("in_stock_only", False))
        res = search_products(
            db,
            q=q,
            category=str(category) if category else None,
            max_price=float(max_price) if isinstance(max_price, (int, float)) else None,
            in_stock_only=in_stock_only,
            limit=20,
        )
        return {
            "products": [_product_to_mcp_dict(item) for item in res.items],
            "truncated": res.total > len(res.items),
        }

    if tool_name == "get_product_details":
        ref = str(arguments.get("product_id") or "").strip()
        if not ref:
            return {"product": None}
        product = db.execute(
            select(Product)
            .options(joinedload(Product.inventory))
            .where((Product.id == ref) | (Product.sku == ref))
        ).scalar_one_or_none()
        if not product or not product.is_active:
            return {"product": None}
        return {"product": _product_to_mcp_dict(to_product_public(product))}

    if tool_name == "check_availability":
        chosen = str(arguments.get("item_id") or arguments.get("event_id") or "").strip()
        item_type = str(arguments.get("item_type") or "product")
        if not chosen or item_type != "product":
            return {
                "item_id": chosen,
                "item_type": item_type,
                "remaining": 0,
                "available": False,
                "sold_out": True,
            }
        product = db.execute(
            select(Product)
            .options(joinedload(Product.inventory))
            .where((Product.id == chosen) | (Product.sku == chosen))
        ).scalar_one_or_none()
        remaining = (
            product.inventory.available_quantity
            if product and product.is_active and product.inventory
            else 0
        )
        return {
            "item_id": product.sku if product else chosen,
            "item_type": "product",
            "remaining": remaining,
            "available": remaining > 0,
            "sold_out": remaining <= 0,
        }

    if tool_name == "get_quote":
        authed = _require_agent_for_tool(agent_key, AgentScope.CART_WRITE)
        item_id = str(arguments.get("item_id") or "").strip()
        item_type = str(arguments.get("item_type") or "product")
        quantity = int(arguments.get("quantity") or 1)
        provider_id = str(arguments.get("provider_id") or "velora")
        if item_type != "product" or not item_id or quantity < 1:
            raise ValueError("Invalid product quote request.")

        product = db.execute(
            select(Product)
            .options(joinedload(Product.inventory))
            .where((Product.id == item_id) | (Product.sku == item_id))
        ).scalar_one_or_none()
        if not product or not product.is_active:
            raise ValueError("Product not found.")

        quote_cart = Cart(
            channel="zivva",
            agent_key_id=authed.id,
            status="active",
            currency=product.currency,
        )
        db.add(quote_cart)
        db.commit()
        loaded = get_owned_cart_or_404(db, quote_cart.id, authed.id)
        updated = add_item_to_cart(db, cart=loaded, product_id=product.id, quantity=quantity)
        quote = build_cart_quote(db, updated, authed)

        expires_at = (datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat().replace("+00:00", "Z")
        fees = []
        if quote.pricing.tax_cents > 0:
            fees.append({"name": "tax", "amount": quote.pricing.tax_cents})
        if quote.pricing.shipping_cents > 0:
            fees.append({"name": "shipping", "amount": quote.pricing.shipping_cents})

        return {
            "contract_version": TRANSACTION_CONTRACT_VERSION,
            "provider_id": provider_id,
            "item_id": product.sku,
            "item_type": "product",
            "title": product.name,
            "quantity": quantity,
            "currency": quote.pricing.currency.upper(),
            "unit_amount": product.price_cents,
            "total_amount": quote.pricing.total_cents,
            "fees": fees,
            "quote_id": quote.cart_id,
            "expires_at": expires_at,
            "available": quote.ready_for_checkout,
            "sandbox": True,
        }

    if tool_name == "place_order":
        authed = _require_agent_for_tool(agent_key, AgentScope.ORDERS_WRITE)
        quote_id = str(arguments.get("quote_id") or "").strip()
        idem_key = str(arguments.get("idempotency_key") or "").strip()
        if not quote_id or not idem_key:
            raise ValueError("quote_id and idempotency_key are required.")

        endpoint = "MCP place_order"
        req_hash = compute_request_hash(arguments)
        replay = get_idempotent_replay(
            db,
            agent_key_id=authed.id,
            endpoint=endpoint,
            idempotency_key=idem_key,
            request_hash=req_hash,
        )
        if replay is not None:
            _code, body = replay
            return body

        raw_addr = arguments.get("shipping_address")
        shipping = (
            ShippingAddress.model_validate(raw_addr)
            if isinstance(raw_addr, dict)
            else DEFAULT_MCP_SHIPPING_ADDRESS
        )
        checkout_payload = CheckoutRequest(
            cart_id=quote_id,
            payment_method=str(arguments.get("payment_method") or "pm_card_visa"),
            shipping_address=shipping,
            external_reference=f"mcp:{idem_key}",
            notes="Placed via Zivva MCP integration",
        )
        status_code, body = execute_checkout(
            db,
            payload=checkout_payload,
            payment_gateway=payment_gateway,
            agent_key=authed,
            ip_address=ip_address,
        )
        if status_code >= 400:
            raise ValueError(str(body.get("detail") or "Order placement failed."))

        result = {
            "contract_version": TRANSACTION_CONTRACT_VERSION,
            "provider_id": "velora",
            "provider_transaction_id": body["id"],
            "transaction_type": "order",
            "status": body["status"],
            "currency": str(body["currency"]).upper(),
            "total_amount": int(body["total_cents"]),
            "provider_reference": body["order_number"],
            "sandbox": True,
            "quote_id": quote_id,
        }
        save_idempotent_response(
            db,
            agent_key_id=authed.id,
            endpoint=endpoint,
            idempotency_key=idem_key,
            request_hash=req_hash,
            response_status_code=200,
            response_body=result,
        )
        db.commit()
        return result

    if tool_name == "get_transaction_status":
        authed = _require_agent_for_tool(agent_key, AgentScope.ORDERS_READ)
        tx_id = str(arguments.get("provider_transaction_id") or "").strip()
        if not tx_id:
            return {"found": False, "sandbox": True}
        try:
            order = get_agent_order_or_404(db, tx_id, agent_key_id=authed.id)
        except HTTPException:
            return {"found": False, "sandbox": True}
        return {
            "found": True,
            "contract_version": TRANSACTION_CONTRACT_VERSION,
            "provider_id": "velora",
            "provider_transaction_id": order.id,
            "transaction_type": "order",
            "status": order.status,
            "payment_status": order.payment_status,
            "currency": order.currency.upper(),
            "total_amount": order.total_cents,
            "provider_reference": order.order_number,
            "sandbox": True,
            "quote_id": order.cart_id or "",
        }

    raise KeyError(f"Unknown tool: {tool_name}")


@router.post("/mcp")
async def mcp_post(
    request: Request,
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    authorization: str | None = Header(default=None, alias="Authorization"),
    mcp_session_id: str | None = Header(default=None, alias="Mcp-Session-Id"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    payment_gateway: PaymentGateway = Depends(get_payment_gateway),
) -> Response:
    agent_key = _optional_agent_key(request, x_api_key, authorization, db, settings)

    try:
        payload = await request.json()
    except Exception:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content=_jsonrpc_error(None, -32700, "Parse error"),
        )

    if not isinstance(payload, dict):
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content=_jsonrpc_error(None, -32600, "Invalid Request"),
        )

    method = payload.get("method")
    req_id = payload.get("id")
    params = payload.get("params") if isinstance(payload.get("params"), dict) else {}
    session_id = mcp_session_id or f"mcp_{uuid.uuid4().hex[:16]}"
    resp_headers = {"Mcp-Session-Id": session_id}

    if req_id is None:
        return Response(status_code=status.HTTP_202_ACCEPTED, headers=resp_headers)

    if method == "initialize":
        client_proto = params.get("protocolVersion") or MCP_PROTOCOL_VERSION
        return JSONResponse(
            headers=resp_headers,
            content=_jsonrpc_ok(
                req_id,
                {
                    "protocolVersion": client_proto,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": "velora-ecommerce-mcp", "version": "1.0.0"},
                },
            ),
        )

    if method == "ping":
        return JSONResponse(headers=resp_headers, content=_jsonrpc_ok(req_id, {}))

    if method == "tools/list":
        return JSONResponse(
            headers=resp_headers,
            content=_jsonrpc_ok(req_id, {"tools": MCP_TOOLS}),
        )

    if method == "tools/call":
        tool_name = str(params.get("name") or "")
        arguments = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        try:
            tool_out = _execute_tool(
                tool_name,
                arguments,
                agent_key=agent_key,
                db=db,
                payment_gateway=payment_gateway,
                ip_address=get_client_ip(request),
            )
            return JSONResponse(
                headers=resp_headers,
                content=_jsonrpc_ok(req_id, _tool_result(tool_out, is_error=False)),
            )
        except PermissionError as exc:
            return JSONResponse(
                status_code=status.HTTP_401_UNAUTHORIZED,
                headers=resp_headers,
                content=_jsonrpc_error(req_id, -32001, str(exc)),
            )
        except KeyError as exc:
            return JSONResponse(
                headers=resp_headers,
                content=_jsonrpc_error(req_id, -32601, str(exc)),
            )
        except Exception as exc:
            return JSONResponse(
                headers=resp_headers,
                content=_jsonrpc_ok(
                    req_id,
                    _tool_result({"error": str(exc)}, is_error=True),
                ),
            )

    return JSONResponse(
        headers=resp_headers,
        content=_jsonrpc_error(req_id, -32601, f"Method not found: {method}"),
    )


@router.get("/mcp")
def mcp_get() -> Response:
    return Response(status_code=status.HTTP_405_METHOD_NOT_ALLOWED)


@router.delete("/mcp")
def mcp_delete() -> Response:
    return Response(status_code=status.HTTP_200_OK)

