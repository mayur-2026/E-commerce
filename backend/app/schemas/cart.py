from datetime import datetime
from pydantic import BaseModel, Field


class CartItemAdd(BaseModel):
    product_id: str = Field(..., min_length=1)
    quantity: int = Field(default=1, ge=1, le=100)


class CartItemUpdate(BaseModel):
    quantity: int = Field(..., ge=0, le=100)


class CartItemResponse(BaseModel):
    id: str
    product_id: str
    sku: str
    product_name: str
    category: str
    quantity: int
    unit_price_cents: int
    line_total_cents: int
    available_quantity: int
    in_stock: bool


class CartPolicyCheckResponse(BaseModel):
    allowed: bool
    requires_approval: bool
    reason: str | None = None
    per_order_limit_cents: int
    daily_limit_cents: int
    spent_today_cents: int
    remaining_daily_limit_cents: int
    allowed_categories: list[str] | None = None


class CartPricingSummary(BaseModel):
    subtotal_cents: int
    tax_cents: int
    shipping_cents: int
    total_cents: int
    currency: str = "usd"
    item_count: int


class CartResponse(BaseModel):
    id: str
    channel: str
    customer_id: str | None
    agent_key_id: str | None
    status: str
    currency: str
    items: list[CartItemResponse]
    pricing: CartPricingSummary
    policy_check: CartPolicyCheckResponse
    created_at: datetime
    updated_at: datetime


class CartQuoteResponse(BaseModel):
    cart_id: str
    pricing: CartPricingSummary
    policy_check: CartPolicyCheckResponse
    inventory_ok: bool
    inventory_issues: list[str]
    ready_for_checkout: bool
