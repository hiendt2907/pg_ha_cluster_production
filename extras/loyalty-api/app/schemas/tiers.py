"""
Membership Tier Schemas
"""
from pydantic import BaseModel
from typing import Optional
from datetime import datetime


class MembershipTierResponse(BaseModel):
    """Tier definition"""
    tier_id: int
    merchant_id: int
    name: str
    display_order: int
    min_points_lifetime: int
    benefits: dict
    icon_url: Optional[str]
    color_hex: Optional[str]
    description: Optional[str]
    
    class Config:
        from_attributes = True


class CustomerTierResponse(BaseModel):
    """Customer's current tier status"""
    customer_id: int
    current_tier: Optional[MembershipTierResponse]
    next_tier: Optional[MembershipTierResponse]
    points_to_next_tier: Optional[int]
    tier_achieved_at: Optional[datetime]
    tier_expires_at: Optional[datetime]
    lifetime_points: int
    
    class Config:
        from_attributes = True


class TierProgressResponse(BaseModel):
    """Tier upgrade progress"""
    current_tier_name: str
    next_tier_name: Optional[str]
    progress_percentage: float
    points_to_next: int
    lifetime_points_earned: int
