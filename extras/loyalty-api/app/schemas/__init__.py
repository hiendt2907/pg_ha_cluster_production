"""
Pydantic Schemas for Request/Response Validation
"""
from .auth import *
from .member import *
from .merchant import *
from .points import *
from .rewards import *
from .vouchers import *
from .tiers import *
from .referrals import *
from .notifications import *
from .gamification import *

__all__ = [
    # Auth schemas
    "TokenPayload",
    
    # Member schemas
    "MemberRegisterRequest",
    "MemberLoginRequest",
    "TokenResponse",
    "MemberProfileResponse",
    
    # Merchant schemas
    "MerchantAuthRequest",
    "MerchantTokenResponse",
    
    # Point schemas
    "EarnPointsRequest",
    "BurnPointsRequest",
    "RefundPointsRequest",
    "PointBalanceResponse",
    "TransactionHistoryResponse",
    
    # Reward schemas
    "RewardCategoryResponse",
    "RewardItemResponse",
    "RewardRedemptionRequest",
    "RewardRedemptionResponse",
    
    # Voucher schemas
    "VoucherResponse",
    "VoucherRedemptionRequest",
    
    # Tier schemas
    "MembershipTierResponse",
    "CustomerTierResponse",
    
    # Referral schemas
    "ReferralCodeResponse",
    "ReferralStatsResponse",
    
    # Notification schemas
    "NotificationResponse",
    "RegisterPushTokenRequest",
    
    # Gamification schemas
    "LuckyDrawResponse",
    "SpinWheelRequest",
    "DrawHistoryResponse",
]
