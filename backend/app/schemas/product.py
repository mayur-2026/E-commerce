from datetime import datetime
from pydantic import BaseModel, Field, field_validator

from app.schemas.common import ORMBaseModel


class ProductPublic(ORMBaseModel):
    id: str
    sku: str
    name: str
    description: str
    category: str
    price_cents: int
    price_amount: float
    currency: str
    image_url: str | None
    attributes: dict
    is_active: bool
    stock_quantity: int
    reserved_quantity: int
    available_quantity: int
    in_stock: bool
    created_at: datetime
    updated_at: datetime


class ProductListResponse(BaseModel):
    items: list[ProductPublic]
    total: int
    limit: int
    offset: int


class CategorySummary(BaseModel):
    category: str
    product_count: int
    in_stock_count: int


class ProductCreate(BaseModel):
    sku: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=2, max_length=200)
    description: str = Field(default="")
    category: str = Field(..., min_length=2, max_length=100)
    price_cents: int = Field(..., ge=0)
    currency: str = Field(default="usd", min_length=3, max_length=3)
    image_url: str | None = Field(default=None, max_length=500)
    attributes: dict = Field(default_factory=dict)
    stock_quantity: int = Field(default=0, ge=0)
    is_active: bool = Field(default=True)

    @field_validator("category", "currency")
    @classmethod
    def normalize_lower(cls, value: str) -> str:
        return value.strip().lower()


class ProductUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = None
    category: str | None = Field(default=None, min_length=2, max_length=100)
    price_cents: int | None = Field(default=None, ge=0)
    image_url: str | None = Field(default=None, max_length=500)
    attributes: dict | None = None
    is_active: bool | None = None

    @field_validator("category")
    @classmethod
    def normalize_category(cls, value: str | None) -> str | None:
        return value.strip().lower() if value is not None else None


class InventoryUpdate(BaseModel):
    stock_quantity: int = Field(..., ge=0)
