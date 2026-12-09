from datetime import datetime
from pydantic import BaseModel, Field, field_validator

from app.core.security import DEFAULT_AGENT_SCOPES, validate_scopes
from app.schemas.common import ORMBaseModel


class AgentKeyCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    agent_identifier: str = Field(default="zivva", min_length=2, max_length=64)
    scopes: list[str] = Field(default_factory=lambda: list(DEFAULT_AGENT_SCOPES))
    per_order_limit_cents: int = Field(default=25000, ge=0)
    daily_limit_cents: int = Field(default=100000, ge=0)
    allowed_categories: list[str] | None = Field(default=None)
    require_approval_above_limit: bool = Field(default=False)
    expires_at: datetime | None = Field(default=None)

    @field_validator("scopes")
    @classmethod
    def check_scopes(cls, value: list[str]) -> list[str]:
        return validate_scopes(value)

    @field_validator("allowed_categories")
    @classmethod
    def normalize_categories(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        return [item.strip().lower() for item in value if item.strip()]


class AgentKeyUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    scopes: list[str] | None = None
    per_order_limit_cents: int | None = Field(default=None, ge=0)
    daily_limit_cents: int | None = Field(default=None, ge=0)
    allowed_categories: list[str] | None = None
    clear_allowed_categories: bool = False
    require_approval_above_limit: bool | None = None
    is_active: bool | None = None
    expires_at: datetime | None = None

    @field_validator("scopes")
    @classmethod
    def check_scopes(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        return validate_scopes(value)

    @field_validator("allowed_categories")
    @classmethod
    def normalize_categories(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        return [item.strip().lower() for item in value if item.strip()]


class AgentKeyPublic(ORMBaseModel):
    id: str
    name: str
    agent_identifier: str
    key_prefix: str
    scopes: list[str]
    per_order_limit_cents: int
    daily_limit_cents: int
    allowed_categories: list[str] | None
    require_approval_above_limit: bool
    is_active: bool
    expires_at: datetime | None
    last_used_at: datetime | None
    created_at: datetime
    updated_at: datetime


class AgentKeyCreatedResponse(BaseModel):
    api_key: str
    warning: str = "Store this API key securely. It will not be shown again."
    key: AgentKeyPublic


class AgentIdentityResponse(BaseModel):
    key_id: str
    name: str
    agent_identifier: str
    key_prefix: str
    scopes: list[str]
    per_order_limit_cents: int
    daily_limit_cents: int
    spent_today_cents: int
    remaining_daily_limit_cents: int
    allowed_categories: list[str] | None
    require_approval_above_limit: bool
    currency: str = "usd"
