from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.deps import get_client_ip, get_db, require_admin_key
from app.db.seed import seed_catalog
from app.models.cart import CartItem
from app.models.order import OrderItem
from app.models.product import Inventory, Product
from app.schemas.common import MessageResponse
from app.schemas.product import (
    InventoryUpdate,
    ProductCreate,
    ProductListResponse,
    ProductPublic,
    ProductUpdate,
)
from app.services.catalog import search_products, to_product_public
from app.services.policy import record_audit_event

router = APIRouter(
    prefix="/admin/products",
    tags=["admin-products"],
    dependencies=[Depends(require_admin_key)],
)


@router.get(
    "",
    response_model=ProductListResponse,
    summary="List all catalog products (including inactive) for store admins",
)
def admin_list_products(
    q: str | None = Query(default=None),
    category: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> ProductListResponse:
    return search_products(
        db,
        q=q,
        category=category,
        include_inactive=True,
        limit=limit,
        offset=offset,
    )


@router.post(
    "",
    response_model=ProductPublic,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new catalog product with initial inventory",
)
def create_product(
    payload: ProductCreate,
    request: Request,
    db: Session = Depends(get_db),
) -> ProductPublic:
    existing = db.execute(select(Product).where(Product.sku == payload.sku)).scalar_one_or_none()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Product with SKU '{payload.sku}' already exists.",
        )

    product = Product(
        sku=payload.sku,
        name=payload.name,
        description=payload.description,
        category=payload.category,
        price_cents=payload.price_cents,
        currency=payload.currency,
        image_url=payload.image_url,
        attributes=payload.attributes,
        is_active=payload.is_active,
    )
    db.add(product)
    db.flush()

    inventory = Inventory(
        product_id=product.id,
        stock_quantity=payload.stock_quantity,
        reserved_quantity=0,
    )
    db.add(inventory)
    record_audit_event(
        db,
        action="admin.product.created",
        actor_type="admin",
        resource_type="product",
        resource_id=product.id,
        details={"sku": product.sku, "price_cents": product.price_cents},
        ip_address=get_client_ip(request),
    )
    db.commit()

    created = db.execute(
        select(Product).options(joinedload(Product.inventory)).where(Product.id == product.id)
    ).scalar_one()
    return to_product_public(created)


@router.patch(
    "/{product_id}",
    response_model=ProductPublic,
    summary="Update product details, price, or active status",
)
def update_product(
    product_id: str,
    payload: ProductUpdate,
    request: Request,
    db: Session = Depends(get_db),
) -> ProductPublic:
    product = db.execute(
        select(Product).options(joinedload(Product.inventory)).where(Product.id == product_id)
    ).scalar_one_or_none()
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")

    updates = payload.model_dump(exclude_unset=True)
    for field, value in updates.items():
        setattr(product, field, value)

    record_audit_event(
        db,
        action="admin.product.updated",
        actor_type="admin",
        resource_type="product",
        resource_id=product.id,
        details={"updated_fields": sorted(updates.keys())},
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(product)
    return to_product_public(product)


@router.delete(
    "/{product_id}",
    response_model=MessageResponse,
    summary="Delete a product (or archive if referenced by past orders/carts)",
)
def delete_product(
    product_id: str,
    request: Request,
    db: Session = Depends(get_db),
) -> MessageResponse:
    product = db.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")

    has_orders = db.execute(
        select(OrderItem.id).where(OrderItem.product_id == product.id).limit(1)
    ).scalar_one_or_none()
    has_carts = db.execute(
        select(CartItem.id).where(CartItem.product_id == product.id).limit(1)
    ).scalar_one_or_none()

    if has_orders or has_carts:
        product.is_active = False
        record_audit_event(
            db,
            action="admin.product.archived",
            actor_type="admin",
            resource_type="product",
            resource_id=product.id,
            details={"sku": product.sku},
            ip_address=get_client_ip(request),
        )
        db.commit()
        return MessageResponse(
            message=f"Product '{product.sku}' is referenced by existing carts/orders and was archived (inactive)."
        )

    sku = product.sku
    db.delete(product)
    record_audit_event(
        db,
        action="admin.product.deleted",
        actor_type="admin",
        resource_type="product",
        resource_id=product_id,
        details={"sku": sku},
        ip_address=get_client_ip(request),
    )
    db.commit()
    return MessageResponse(message=f"Product '{sku}' deleted.")


@router.post(
    "/seed",
    summary="Idempotently seed sample multi-category products for testing",
)
def admin_seed_products(
    request: Request,
    db: Session = Depends(get_db),
) -> dict[str, int]:
    result = seed_catalog(db)
    record_audit_event(
        db,
        action="admin.catalog.seeded",
        actor_type="admin",
        details=result,
        ip_address=get_client_ip(request),
    )
    db.commit()
    return result


@router.patch(
    "/{product_id}/inventory",
    response_model=ProductPublic,
    summary="Set product stock quantity",
)
def update_product_inventory(
    product_id: str,
    payload: InventoryUpdate,
    request: Request,
    db: Session = Depends(get_db),
) -> ProductPublic:
    product = db.execute(
        select(Product).options(joinedload(Product.inventory)).where(Product.id == product_id)
    ).scalar_one_or_none()
    if not product or not product.inventory:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")

    if payload.stock_quantity < product.inventory.reserved_quantity:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Stock quantity cannot be less than currently reserved quantity.",
        )

    product.inventory.stock_quantity = payload.stock_quantity
    record_audit_event(
        db,
        action="admin.inventory.updated",
        actor_type="admin",
        resource_type="product",
        resource_id=product.id,
        details={"stock_quantity": payload.stock_quantity},
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(product)
    return to_product_public(product)


@router.delete(
    "/{product_id}",
    response_model=MessageResponse,
    summary="Delete a product (or archive if referenced by past orders/carts)",
)
def delete_product(
    product_id: str,
    request: Request,
    db: Session = Depends(get_db),
) -> MessageResponse:
    product = db.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")

    has_orders = db.execute(
        select(OrderItem.id).where(OrderItem.product_id == product.id).limit(1)
    ).scalar_one_or_none()
    has_carts = db.execute(
        select(CartItem.id).where(CartItem.product_id == product.id).limit(1)
    ).scalar_one_or_none()

    if has_orders or has_carts:
        product.is_active = False
        record_audit_event(
            db,
            action="admin.product.archived",
            actor_type="admin",
            resource_type="product",
            resource_id=product.id,
            details={"sku": product.sku},
            ip_address=get_client_ip(request),
        )
        db.commit()
        return MessageResponse(
            message=f"Product '{product.sku}' is referenced by existing carts/orders and was archived (inactive)."
        )

    sku = product.sku
    db.delete(product)
    record_audit_event(
        db,
        action="admin.product.deleted",
        actor_type="admin",
        resource_type="product",
        resource_id=product_id,
        details={"sku": sku},
        ip_address=get_client_ip(request),
    )
    db.commit()
    return MessageResponse(message=f"Product '{sku}' deleted.")


@router.post(
    "/seed",
    summary="Idempotently seed sample multi-category products for testing",
)
def admin_seed_products(
    request: Request,
    db: Session = Depends(get_db),
) -> dict[str, int]:
    result = seed_catalog(db)
    record_audit_event(
        db,
        action="admin.catalog.seeded",
        actor_type="admin",
        details=result,
        ip_address=get_client_ip(request),
    )
    db.commit()
    return result
