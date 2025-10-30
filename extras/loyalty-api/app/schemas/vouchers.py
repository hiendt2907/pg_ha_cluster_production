"""
Voucher Schemas
"""
from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime


class VoucherResponse(BaseModel):
    """Voucher detail"""
    voucher_id: int
    merchant_id: int
    code: str
    type: str  # "percentage" | "fixed"
    value: float
    min_purchase_amount: float
    max_discount_amount: Optional[float]
    usage_limit: Optional[int]
    usage_count: int
    valid_from: datetime
    valid_until: datetime
    status: str
    
    # Computed fields
    is_available: bool = True
    can_use: bool = True
    
    class Config:
        from_attributes = True


class VoucherListResponse(BaseModel):
    """Available vouchers"""
    total: int
    items: list[VoucherResponse]


class VoucherRedemptionRequest(BaseModel):
    """Redeem voucher"""
    voucher_code: str = Field(..., description="Voucher code to redeem")
    order_reference: str = Field(..., description="Order/transaction reference")
    purchase_amount: float = Field(..., gt=0, description="Purchase amount to apply voucher")


class VoucherRedemptionResponse(BaseModel):
    """Voucher redemption result"""
    redemption_id: int
    voucher_id: int
    voucher_code: str
    discount_amount: float
    order_reference: str
    redeemed_at: datetime
    
    class Config:
        from_attributes = True


class MyVoucherResponse(BaseModel):
    """Customer's voucher history"""
    total_redeemed: int
    items: list[VoucherRedemptionResponse]
