from fastapi import APIRouter

from app.api.v1 import (
    admin_auth,
    admin_customers,
    admin_keys,
    admin_orders,
    admin_products,
    agent,
    carts,
    health,
    integrations_zivva,
    orders,
    products,
    storefront,
    webhooks,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(storefront.router)
api_router.include_router(integrations_zivva.router)
api_router.include_router(agent.router)
api_router.include_router(products.router)
api_router.include_router(carts.router)
api_router.include_router(orders.router)
api_router.include_router(admin_auth.router)
api_router.include_router(admin_keys.router)
api_router.include_router(admin_products.router)
api_router.include_router(admin_orders.router)
api_router.include_router(admin_customers.router)
api_router.include_router(webhooks.router)
