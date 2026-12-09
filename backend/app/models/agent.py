from datetime import datetime
from sqlalchemy import Boolean, CheckConstraint, DateTime, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.security import DEFAULT_AGENT_SCOPES
from app.db.base import Base, TimestampMixin, new_uuid


class AgentApiKey(TimestampMixin, Base):
    """Dedicated API credential and autonomous purchase policy for an AI agent."""

    __tablename__ = "agent_api_keys"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    agent_identifier: Mapped[str] = mapped_column(String(64), nullable=False, default="zivva")
    key_prefix: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    key_hash: Mapped[str] = mapped_column(String(128), nullable=False)

    scopes: Mapped[list[str]] = mapped_column(
        JSON,
        nullable=False,
        default=lambda: list(DEFAULT_AGENT_SCOPES),
    )
    per_order_limit_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=25000)
    daily_limit_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=100000)
    # None => all categories permitted; list[str] => strict allowlist
    allowed_categories: Mapped[list[str] | None] = mapped_column(JSON, nullable=True, default=None)
    require_approval_above_limit: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
    )

    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "per_order_limit_cents >= 0",
            name="ck_agent_keys_per_order_limit_non_negative",
        ),
        CheckConstraint(
            "daily_limit_cents >= 0",
            name="ck_agent_keys_daily_limit_non_negative",
        ),
    )
