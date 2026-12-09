import hmac
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.deps import authenticate_admin_user, get_client_ip, get_db
from app.core.security import create_admin_token, hash_password, verify_password
from app.models.admin_user import AdminUser
from app.schemas.admin import AdminAuthResponse, AdminLogin, AdminSignup, AdminUserPublic
from app.services.policy import record_audit_event

router = APIRouter(prefix="/admin/auth", tags=["admin-auth"])


@router.post(
    "/signup",
    response_model=AdminAuthResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new store administrator account",
)
def admin_signup(
    payload: AdminSignup,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AdminAuthResponse:
    if settings.ADMIN_SIGNUP_CODE:
        provided = (payload.signup_code or "").strip()
        if not hmac.compare_digest(provided, settings.ADMIN_SIGNUP_CODE):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invalid admin signup invite code.",
            )

    existing = db.execute(
        select(AdminUser).where(AdminUser.email == payload.email)
    ).scalar_one_or_none()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An admin account with this email already exists.",
        )

    admin_user = AdminUser(
        email=payload.email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role="admin",
        is_active=True,
    )
    db.add(admin_user)
    db.flush()

    record_audit_event(
        db,
        action="admin.account.registered",
        actor_type="admin",
        resource_type="admin_user",
        resource_id=admin_user.id,
        details={"email": admin_user.email},
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(admin_user)

    token = create_admin_token(admin_user.id, settings.CUSTOMER_TOKEN_SECRET)
    return AdminAuthResponse(
        access_token=token,
        admin=AdminUserPublic.model_validate(admin_user),
    )


@router.post(
    "/login",
    response_model=AdminAuthResponse,
    summary="Sign in to the store admin dashboard",
)
def admin_login(
    payload: AdminLogin,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AdminAuthResponse:
    admin_user = db.execute(
        select(AdminUser).where(AdminUser.email == payload.email)
    ).scalar_one_or_none()
    if not admin_user or not verify_password(payload.password, admin_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    if not admin_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin account is inactive.",
        )

    token = create_admin_token(admin_user.id, settings.CUSTOMER_TOKEN_SECRET)
    return AdminAuthResponse(
        access_token=token,
        admin=AdminUserPublic.model_validate(admin_user),
    )


@router.get(
    "/me",
    response_model=AdminUserPublic,
    summary="Get the currently signed-in admin profile",
)
def admin_me(
    admin_user: AdminUser = Depends(authenticate_admin_user),
) -> AdminUserPublic:
    return AdminUserPublic.model_validate(admin_user)
