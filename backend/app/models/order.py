from sqlalchemy import CheckConstraint, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, new_uuid


class Order(TimestampMixin, Base):
    __tablename__ = "orders"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    order_number: Mapped[str] = mapped_column(String(40), unique=True, index=True, nullable=False)
    channel: Mapped[str] = mapped_column(String(16), index=True, nullable=False, default="zivva")
    customer_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("customers.id", ondelete="RESTRICT"),
        index=True,
        nullable=True,
    )
    guest_email: Mapped[str | None] = mapped_column(
        String(255),
        index=True,
        nullable=True,
    )
    agent_key_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("agent_api_keys.id", ondelete="RESTRICT"),
        index=True,
        nullable=True,
    )
    cart_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("carts.id", ondelete="SET NULL"),
        nullable=True,
    )
    external_reference: Mapped[str | None] = mapped_column(String(120), nullable=True)

    status: Mapped[str] = mapped_column(String(32), index=True, nullable=False, default="pending_payment")
    payment_status: Mapped[str] = mapped_column(String(32), index=True, nullable=False, default="unpaid")
    approval_status: Mapped[str] = mapped_column(String(32), nullable=False, default="not_required")
    approval_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    subtotal_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    tax_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    shipping_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="usd")

    stripe_payment_intent_id: Mapped[str | None] = mapped_column(
        String(128),
        unique=True,
        nullable=True,
    )
    shipping_address: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    refund_status: Mapped[str] = mapped_column(
        String(32),
        index=True,
        nullable=False,
        default="none",
    )
    refund_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    items: Mapped[list["OrderItem"]] = relationship(
        back_populates="order",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        CheckConstraint(
            "(customer_id IS NOT NULL) OR (agent_key_id IS NOT NULL) OR (guest_email IS NOT NULL)",
            name="ck_orders_owner_present",
        ),
        CheckConstraint("subtotal_cents >= 0", name="ck_orders_subtotal_non_negative"),
        CheckConstraint("tax_cents >= 0", name="ck_orders_tax_non_negative"),
        CheckConstraint("shipping_cents >= 0", name="ck_orders_shipping_non_negative"),
        CheckConstraint("total_cents >= 0", name="ck_orders_total_non_negative"),
    )


class OrderItem(Base):
    __tablename__ = "order_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    order_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("orders.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    product_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
    )
    product_name: Mapped[str] = mapped_column(String(200), nullable=False)
    product_sku: Mapped[str] = mapped_column(String(64), nullable=False)
    category: Mapped[str] = mapped_column(String(100), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    line_total_cents: Mapped[int] = mapped_column(Integer, nullable=False)

    order: Mapped[Order] = relationship(back_populates="items")

    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_order_items_quantity_positive"),
        CheckConstraint("unit_price_cents >= 0", name="ck_order_items_unit_price_non_negative"),
        CheckConstraint("line_total_cents >= 0", name="ck_order_items_line_total_non_negative"),
    )
