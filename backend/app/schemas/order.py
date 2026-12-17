from datetime import datetime
from pydantic import BaseModel, Field, field_validator

from app.schemas.cart import CartPricingSummary
from app.schemas.common import ORMBaseModel


class ShippingAddress(BaseModel):
    recipient_name: str = Field(..., min_length=2, max_length=120)
    line1: str = Field(..., min_length=2, max_length=200)
    line2: str | None = Field(default=None, max_length=200)
    city: str = Field(..., min_length=2, max_length=100)
    state: str = Field(..., min_length=2, max_length=100)
    postal_code: str = Field(..., min_length=2, max_length=20)
    country: str = Field(default="US", min_length=2, max_length=2)


class CheckoutRequest(BaseModel):
    cart_id: str | None = Field(
        default=None,
        description="Optional cart ID; defaults to the caller's active cart.",
    )
    payment_method: str = Field(
        default="pm_card_visa",
        min_length=3,
        max_length=128,
        description="Stripe Test Mode payment method token (e.g. pm_card_visa).",
    )
    shipping_address: ShippingAddress
    external_reference: str | None = Field(
        default=None,
        max_length=120,
        description="Optional external user/session reference (e.g. Zivva request ID).",
    )
    notes: str | None = Field(default=None, max_length=500)


class GuestQuoteItem(BaseModel):
    product_id: str = Field(..., min_length=1, max_length=64)
    quantity: int = Field(default=1, ge=1, le=50)


class GuestQuoteRequest(BaseModel):
    items: list[GuestQuoteItem] = Field(..., min_length=1, max_length=20)


class GuestQuoteLineItem(BaseModel):
    product_id: str
    sku: str
    product_name: str
    category: str
    image_url: str | None = None
    quantity: int
    unit_price_cents: int
    line_total_cents: int
    available_quantity: int
    in_stock: bool


class GuestQuoteResponse(BaseModel):
    items: list[GuestQuoteLineItem]
    pricing: CartPricingSummary


class GuestCheckoutRequest(BaseModel):
    items: list[GuestQuoteItem] = Field(..., min_length=1, max_length=20)
    email: str = Field(..., min_length=5, max_length=255)
    phone: str | None = Field(default=None, max_length=32)
    payment_method: str = Field(
        default="pm_card_visa",
        min_length=3,
        max_length=128,
        description="Stripe Test Mode payment method token (e.g. pm_card_visa).",
    )
    shipping_address: ShippingAddress
    external_reference: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=500)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if "@" not in cleaned or "." not in cleaned.split("@")[-1]:
            raise ValueError("Invalid email address.")
        return cleaned


class OrderItemPublic(ORMBaseModel):
    id: str
    product_id: str
    product_name: str
    product_sku: str
    category: str
    quantity: int
    unit_price_cents: int
    line_total_cents: int


class OrderPublic(ORMBaseModel):
    id: str
    order_number: str
    channel: str
    customer_id: str | None
    guest_email: str | None = None
    agent_key_id: str | None
    cart_id: str | None
    external_reference: str | None
    status: str
    payment_status: str
    approval_status: str
    approval_reason: str | None
    subtotal_cents: int
    tax_cents: int
    shipping_cents: int
    total_cents: int
    currency: str
    stripe_payment_intent_id: str | None
    shipping_address: dict
    notes: str | None
    refund_status: str = "none"
    refund_reason: str | None = None
    items: list[OrderItemPublic]
    created_at: datetime
    updated_at: datetime


class OrderListResponse(BaseModel):
    items: list[OrderPublic]
    total: int
    limit: int
    offset: int


class OrderPaymentStatusResponse(BaseModel):
    order_id: str
    order_number: str
    order_status: str
    payment_status: str
    approval_status: str
    payment_verified: bool
    stripe_payment_intent_id: str | None
    total_cents: int
    currency: str


class CustomerRefundRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=300)


class ApprovalDecisionRequest(BaseModel):
    payment_method: str = Field(default="pm_card_visa", min_length=3, max_length=128)
    reason: str | None = Field(default=None, max_length=500)
