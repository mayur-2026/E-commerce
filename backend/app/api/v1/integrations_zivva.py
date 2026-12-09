"""Dedicated Zivva Server-to-Server Integration Layer (/api/v1/integrations/zivva/*).

All endpoints in this layer delegate to the exact same backend services
(Catalog, Cart, Policy, Payments, Orders) used by the Customer Website.
"""

from fastapi import APIRouter

from app.api.v1 import agent, carts, orders, products

router = APIRouter(prefix="/integrations/zivva", tags=["zivva-integration"])

# Mount the same scoped handlers under /api/v1/integrations/zivva/*
router.include_router(agent.router)
router.include_router(products.router)
router.include_router(carts.router)
router.include_router(orders.router)
