from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.models.product import Inventory, Product
from app.schemas.product import CategorySummary, ProductListResponse, ProductPublic


def to_product_public(product: Product) -> ProductPublic:
    inv = product.inventory
    stock_qty = inv.stock_quantity if inv else 0
    reserved_qty = inv.reserved_quantity if inv else 0
    available_qty = inv.available_quantity if inv else 0
    return ProductPublic(
        id=product.id,
        sku=product.sku,
        name=product.name,
        description=product.description,
        category=product.category,
        price_cents=product.price_cents,
        price_amount=round(product.price_cents / 100.0, 2),
        currency=product.currency,
        image_url=product.image_url,
        attributes=product.attributes or {},
        is_active=product.is_active,
        stock_quantity=stock_qty,
        reserved_quantity=reserved_qty,
        available_quantity=available_qty,
        in_stock=product.is_active and available_qty > 0,
        created_at=product.created_at,
        updated_at=product.updated_at,
    )


def search_products(
    db: Session,
    *,
    q: str | None = None,
    category: str | None = None,
    min_price_cents: int | None = None,
    max_price_cents: int | None = None,
    min_price: float | None = None,
    max_price: float | None = None,
    in_stock_only: bool = False,
    include_inactive: bool = False,
    sort_by: str = "newest",
    limit: int = 20,
    offset: int = 0,
) -> ProductListResponse:
    stmt = select(Product).join(Inventory, Product.id == Inventory.product_id).options(
        joinedload(Product.inventory)
    )

    if not include_inactive:
        stmt = stmt.where(Product.is_active.is_(True))

    if q:
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Product.name.ilike(pattern),
                Product.description.ilike(pattern),
                Product.sku.ilike(pattern),
                Product.category.ilike(pattern),
            )
        )

    if category:
        stmt = stmt.where(func.lower(Product.category) == category.strip().lower())

    effective_min = min_price_cents if min_price_cents is not None else (
        int(round(min_price * 100)) if min_price is not None else None
    )
    effective_max = max_price_cents if max_price_cents is not None else (
        int(round(max_price * 100)) if max_price is not None else None
    )

    if effective_min is not None:
        stmt = stmt.where(Product.price_cents >= effective_min)

    if effective_max is not None:
        stmt = stmt.where(Product.price_cents <= effective_max)

    if in_stock_only:
        stmt = stmt.where((Inventory.stock_quantity - Inventory.reserved_quantity) > 0)

    count_stmt = select(func.count()).select_from(stmt.subquery())
    total = int(db.execute(count_stmt).scalar_one() or 0)

    sort_map = {
        "price_asc": asc(Product.price_cents),
        "price_desc": desc(Product.price_cents),
        "name_asc": asc(Product.name),
        "newest": desc(Product.created_at),
    }
    order_clause = sort_map.get(sort_by, desc(Product.created_at))

    rows = (
        db.execute(stmt.order_by(order_clause, asc(Product.sku)).limit(limit).offset(offset))
        .scalars()
        .all()
    )

    return ProductListResponse(
        items=[to_product_public(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


def list_categories(db: Session) -> list[CategorySummary]:
    rows = (
        db.execute(
            select(Product)
            .join(Inventory, Product.id == Inventory.product_id)
            .options(joinedload(Product.inventory))
            .where(Product.is_active.is_(True))
        )
        .scalars()
        .all()
    )
    summary: dict[str, list[int]] = {}
    for prod in rows:
        cat = prod.category.lower()
        counts = summary.setdefault(cat, [0, 0])
        counts[0] += 1
        if prod.inventory and prod.inventory.available_quantity > 0:
            counts[1] += 1

    return [
        CategorySummary(
            category=cat,
            product_count=counts[0],
            in_stock_count=counts[1],
        )
        for cat, counts in sorted(summary.items())
    ]
