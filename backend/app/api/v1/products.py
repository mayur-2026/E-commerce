from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.deps import get_db, require_agent_scopes
from app.core.security import AgentScope
from app.models.agent import AgentApiKey
from app.models.product import Product
from app.schemas.product import CategorySummary, ProductListResponse, ProductPublic
from app.services.catalog import list_categories, search_products, to_product_public

router = APIRouter(
    prefix="/products",
    tags=["products-discovery"],
)


@router.get(
    "",
    response_model=ProductListResponse,
    summary="Search and filter products with real-time stock availability",
)
def discover_products(
    q: str | None = Query(default=None, description="Search query across name, description, SKU, and category"),
    category: str | None = Query(default=None, description="Filter by exact category"),
    min_price_cents: int | None = Query(default=None, ge=0),
    max_price_cents: int | None = Query(default=None, ge=0),
    min_price: float | None = Query(default=None, ge=0, description="Minimum price in major currency units"),
    max_price: float | None = Query(default=None, ge=0, description="Maximum price in major currency units"),
    in_stock_only: bool = Query(default=False, description="Only return products with available stock > 0"),
    sort_by: str = Query(
        default="newest",
        pattern="^(newest|price_asc|price_desc|name_asc)$",
    ),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    _agent: AgentApiKey = Depends(require_agent_scopes(AgentScope.PRODUCTS_READ)),
    db: Session = Depends(get_db),
) -> ProductListResponse:
    return search_products(
        db,
        q=q,
        category=category,
        min_price_cents=min_price_cents,
        max_price_cents=max_price_cents,
        min_price=min_price,
        max_price=max_price,
        in_stock_only=in_stock_only,
        sort_by=sort_by,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/categories",
    response_model=list[CategorySummary],
    summary="List available product categories and stock counts",
)
def get_product_categories(
    _agent: AgentApiKey = Depends(require_agent_scopes(AgentScope.PRODUCTS_READ)),
    db: Session = Depends(get_db),
) -> list[CategorySummary]:
    return list_categories(db)


@router.get(
    "/{product_id}",
    response_model=ProductPublic,
    summary="Get full product details, pricing, and inventory by ID or SKU",
)
def get_product_detail(
    product_id: str,
    _agent: AgentApiKey = Depends(require_agent_scopes(AgentScope.PRODUCTS_READ)),
    db: Session = Depends(get_db),
) -> ProductPublic:
    product = db.execute(
        select(Product)
        .options(joinedload(Product.inventory))
        .where((Product.id == product_id) | (Product.sku == product_id))
    ).scalar_one_or_none()
    if not product or not product.is_active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")
    return to_product_public(product)
