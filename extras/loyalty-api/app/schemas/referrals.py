"""
Referral Program Schemas
"""
from pydantic import BaseModel
from typing import Optional
from datetime import datetime


class ReferralCodeResponse(BaseModel):
    """Customer's referral code"""
    referral_code: str
    referrer_customer_id: int
    created_at: datetime


class ApplyReferralRequest(BaseModel):
    """Apply referral code during registration"""
    referral_code: str


class ReferralDetailResponse(BaseModel):
    """Referral record"""
    referral_id: int
    merchant_id: int
    referrer_customer_id: int
    referred_customer_id: Optional[int]
    referred_customer_name: Optional[str] = None
    referral_code: str
    status: str
    referrer_reward_points: Optional[int]
    referred_reward_points: Optional[int]
    created_at: datetime
    completed_at: Optional[datetime]
    rewarded_at: Optional[datetime]
    
    class Config:
        from_attributes = True


class ReferralStatsResponse(BaseModel):
    """Referral statistics for customer"""
    total_referrals: int
    completed_referrals: int
    pending_referrals: int
    total_points_earned: int
    referral_code: str
    referrals: list[ReferralDetailResponse]
