from datetime import datetime
from pydantic import BaseModel, Field, field_validator

from app.schemas.common import ORMBaseModel


class AdminSignup(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)
    full_name: str = Field(..., min_length=2, max_length=120)
    password: str = Field(..., min_length=6, max_length=128)
    signup_code: str | None = Field(default=None)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if "@" not in cleaned or "." not in cleaned.split("@")[-1]:
            raise ValueError("Invalid email address.")
        return cleaned


class AdminLogin(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()


class AdminUserPublic(ORMBaseModel):
    id: str
    email: str
    full_name: str
    role: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


class AdminAuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    admin: AdminUserPublic


class AdminCustomerCreate(BaseModel):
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


class AdminCustomerUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    phone: str | None = Field(default=None, max_length=32)
    is_active: bool | None = None


class AdminOrderUpdate(BaseModel):
    status: str | None = Field(
        default=None,
        pattern="^(pending_payment|confirmed|processing|shipped|delivered|cancelled|failed)$",
    )
    payment_status: str | None = Field(
        default=None,
        pattern="^(unpaid|requires_action|paid|failed|refunded)$",
    )
    notes: str | None = Field(default=None, max_length=500)


class AdminRefundRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=300)
    restock: bool = Field(default=True)
