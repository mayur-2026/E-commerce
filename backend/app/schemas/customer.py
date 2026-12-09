from datetime import datetime
from pydantic import BaseModel, Field, field_validator

from app.schemas.common import ORMBaseModel


class CustomerRegister(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)
    full_name: str = Field(..., min_length=2, max_length=120)
    password: str = Field(..., min_length=6, max_length=128)
    phone: str | None = Field(default=None, max_length=32)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if "@" not in cleaned or "." not in cleaned.split("@")[-1]:
            raise ValueError("Invalid email address.")
        return cleaned


class CustomerLogin(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()


class CustomerUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    phone: str | None = Field(default=None, max_length=32)
    default_shipping_address: dict | None = None


class CustomerPublic(ORMBaseModel):
    id: str
    email: str
    full_name: str
    phone: str | None
    default_shipping_address: dict
    is_active: bool
    created_at: datetime
    updated_at: datetime


class CustomerAuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    customer: CustomerPublic


class AdminCustomerSummary(ORMBaseModel):
    id: str
    email: str
    full_name: str
    phone: str | None
    is_active: bool
    order_count: int
    total_spent_cents: int
    created_at: datetime
