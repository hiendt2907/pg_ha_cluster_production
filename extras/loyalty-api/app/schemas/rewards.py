"""
Rewards Catalog Schemas
"""
from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime


class RewardCategoryResponse(BaseModel):
    """Reward category"""
    category_id: int
    name: str
    description: Optional[str]
    icon_url: Optional[str]
    display_order: int
    is_active: bool
    
    class Config:
        from_attributes = True


class RewardItemResponse(BaseModel):
    """Reward item detail"""
    reward_id: int
    merchant_id: int
    category_id: Optional[int]
    category_name: Optional[str] = None
    name: str
    description: Optional[str]
    image_url: Optional[str]
    images: list[str] = []
    points_required: int
    stock_quantity: Optional[int]
    stock_available: Optional[int] = None  # stock_quantity - stock_reserved
    valid_from: Optional[datetime]
    valid_until: Optional[datetime]
    terms_conditions: Optional[str]
    is_featured: bool
    is_active: bool
    
    class Config:
        from_attributes = True


class RewardListResponse(BaseModel):
    """Paginated reward list"""
    total: int
    page: int
    page_size: int
    categories: list[RewardCategoryResponse]
    items: list[RewardItemResponse]


class RewardRedemptionRequest(BaseModel):
    """Redeem reward"""
    reward_id: int
    delivery_address: Optional[dict] = Field(
        None,
        description="Delivery address JSON: {street, city, postal_code, country}"
    )
    delivery_phone: Optional[str] = None
    notes: Optional[str] = None


class RewardRedemptionResponse(BaseModel):
    """Redemption record"""
    redemption_id: int
    customer_id: int
    reward_id: int
    reward_name: Optional[str] = None
    points_spent: int
    status: str
    delivery_address: Optional[dict]
    tracking_code: Optional[str]
    redeemed_at: datetime
    approved_at: Optional[datetime]
    shipped_at: Optional[datetime]
    completed_at: Optional[datetime]
    
    class Config:
        from_attributes = True


class RewardRedemptionListResponse(BaseModel):
    """Customer's reward redemption history"""
    total: int
    page: int
    page_size: int
    items: list[RewardRedemptionResponse]
