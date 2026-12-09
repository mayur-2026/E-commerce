from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.core.deps import get_client_ip, get_db, require_admin_key
from app.core.security import hash_password
from app.models.customer import Customer
from app.models.order import Order
from app.schemas.admin import AdminCustomerCreate, AdminCustomerUpdate
from app.schemas.common import MessageResponse
from app.schemas.customer import AdminCustomerSummary, CustomerPublic
from app.services.policy import record_audit_event

router = APIRouter(
    prefix="/admin/customers",
    tags=["admin-customers"],
    dependencies=[Depends(require_admin_key)],
)


@router.get(
    "",
    response_model=list[AdminCustomerSummary],
    summary="List registered customers with order counts and total spend",
)
def list_customers(
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[AdminCustomerSummary]:
    customers = (
        db.execute(select(Customer).order_by(desc(Customer.created_at)).limit(limit))
        .scalars()
        .all()
    )

    stats_rows = db.execute(
        select(
            Order.customer_id,
            func.count(Order.id),
            func.coalesce(func.sum(Order.total_cents), 0),
        )
        .where(Order.customer_id.is_not(None))
        .where(Order.status.not_in(("rejected", "cancelled", "failed")))
        .group_by(Order.customer_id)
    ).all()
    stats_map = {cid: (int(cnt), int(total)) for cid, cnt, total in stats_rows}

    result: list[AdminCustomerSummary] = []
    for cust in customers:
        order_count, total_spent = stats_map.get(cust.id, (0, 0))
        result.append(
            AdminCustomerSummary(
                id=cust.id,
                email=cust.email,
                full_name=cust.full_name,
                phone=cust.phone,
                is_active=cust.is_active,
                order_count=order_count,
                total_spent_cents=total_spent,
                created_at=cust.created_at,
            )
        )
    return result


@router.post(
    "",
    response_model=CustomerPublic,
    status_code=status.HTTP_201_CREATED,
    summary="Create a customer account from the admin portal",
)
def admin_create_customer(
    payload: AdminCustomerCreate,
    request: Request,
    db: Session = Depends(get_db),
) -> CustomerPublic:
    existing = db.execute(
        select(Customer).where(Customer.email == payload.email)
    ).scalar_one_or_none()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A customer with this email already exists.",
        )

    customer = Customer(
        email=payload.email,
        full_name=payload.full_name.strip(),
        phone=payload.phone,
        password_hash=hash_password(payload.password),
        default_shipping_address={},
        is_active=True,
    )
    db.add(customer)
    db.flush()
    record_audit_event(
        db,
        action="admin.customer.created",
        actor_type="admin",
        customer_id=customer.id,
        resource_type="customer",
        resource_id=customer.id,
        details={"email": customer.email},
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(customer)
    return CustomerPublic.model_validate(customer)


@router.patch(
    "/{customer_id}",
    response_model=CustomerPublic,
    summary="Update customer details or active/suspended status",
)
def admin_update_customer(
    customer_id: str,
    payload: AdminCustomerUpdate,
    request: Request,
    db: Session = Depends(get_db),
) -> CustomerPublic:
    customer = db.get(Customer, customer_id)
    if not customer:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found.")

    updates = payload.model_dump(exclude_unset=True)
    for field, value in updates.items():
        setattr(customer, field, value)

    record_audit_event(
        db,
        action="admin.customer.updated",
        actor_type="admin",
        customer_id=customer.id,
        resource_type="customer",
        resource_id=customer.id,
        details={"updated_fields": sorted(updates.keys())},
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(customer)
    return CustomerPublic.model_validate(customer)


@router.delete(
    "/{customer_id}",
    response_model=MessageResponse,
    summary="Remove a customer account (if no orders exist; otherwise deactivate)",
)
def admin_delete_customer(
    customer_id: str,
    request: Request,
    db: Session = Depends(get_db),
) -> MessageResponse:
    customer = db.get(Customer, customer_id)
    if not customer:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found.")

    has_orders = db.execute(
        select(Order.id).where(Order.customer_id == customer.id).limit(1)
    ).scalar_one_or_none()
    if has_orders:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Customer has existing orders and cannot be deleted. Suspend/deactivate the account instead.",
        )

    email = customer.email
    db.delete(customer)
    record_audit_event(
        db,
        action="admin.customer.deleted",
        actor_type="admin",
        resource_type="customer",
        resource_id=customer_id,
        details={"email": email},
        ip_address=get_client_ip(request),
    )
    db.commit()
    return MessageResponse(message=f"Customer '{email}' removed.")
