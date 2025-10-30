"""
API Routers for Loyalty API
"""
from .member_auth import router as member_auth_router
from .member_points import router as member_points_router
from .member_rewards import router as member_rewards_router
from .member_vouchers import router as member_vouchers_router
from .member_tier import router as member_tier_router
from .member_referral import router as member_referral_router
from .member_notifications import router as member_notifications_router
from .member_gamification import router as member_gamification_router

from .merchant_auth import router as merchant_auth_router
from .merchant_points import router as merchant_points_router
from .merchant_admin import router as merchant_admin_router

__all__ = [
    "member_auth_router",
    "member_points_router",
    "member_rewards_router",
    "member_vouchers_router",
    "member_tier_router",
    "member_referral_router",
    "member_notifications_router",
    "member_gamification_router",
    "merchant_auth_router",
    "merchant_points_router",
    "merchant_admin_router",
]
