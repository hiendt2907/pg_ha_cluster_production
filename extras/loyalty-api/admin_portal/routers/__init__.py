"""Admin Portal Routers"""
from admin_portal.routers.merchants import router as merchants_router
from admin_portal.routers.customers import router as customers_router
from admin_portal.routers.rewards import router as rewards_router
from admin_portal.routers.vouchers import router as vouchers_router
from admin_portal.routers.campaigns import router as campaigns_router
from admin_portal.routers.analytics import router as analytics_router
from admin_portal.routers.reconciliation import router as reconciliation_router
from admin_portal.routers.system import router as system_router

__all__ = [
    "merchants_router",
    "customers_router",
    "rewards_router",
    "vouchers_router",
    "campaigns_router",
    "analytics_router",
    "reconciliation_router",
    "system_router",
]
