"""
Points Transaction Schemas
"""
from pydantic import BaseModel, Field, validator
from typing import Optional
from datetime import datetime


class EarnPointsRequest(BaseModel):
    """Earn points payload (merchant → API)"""
    external_customer_id: str = Field(..., description="Merchant's customer ID")
    points: int = Field(..., gt=0, description="Points to earn (positive)")
    order_id: str = Field(..., description="Unique order/transaction ID")
    order_amount: Optional[float] = Field(None, ge=0)
    description: Optional[str] = None
    idempotency_key: str = Field(..., description="Unique key to prevent duplicates")
    metadata: Optional[dict] = None


class BurnPointsRequest(BaseModel):
    """Burn points payload (merchant → API)"""
    external_customer_id: str
    points: int = Field(..., gt=0, description="Points to burn (positive number)")
    order_id: str
    order_amount: Optional[float] = Field(None, ge=0)
    description: Optional[str] = None
    idempotency_key: str
    metadata: Optional[dict] = None


class RefundPointsRequest(BaseModel):
    """Refund points for cancelled order"""
    original_order_id: str = Field(..., description="Original order ID to refund")
    idempotency_key: str


class PointBalanceResponse(BaseModel):
    """Customer point balance"""
    customer_id: int
    merchant_id: int
    external_customer_id: str
    available_points: int
    pending_points: int
    total_earned: int
    total_burned: int
    last_tx_at: Optional[datetime]
    
    class Config:
        from_attributes = True


class TransactionResponse(BaseModel):
    """Point transaction detail"""
    tx_temp_id: int
    customer_id: Optional[int]
    merchant_id: int
    external_customer_id: str
    transaction_type: str
    points: int
    order_id: Optional[str]
    order_amount: Optional[float]
    description: Optional[str]
    status: str
    created_at: datetime
    expires_at: Optional[datetime]
    
    class Config:
        from_attributes = True


class TransactionHistoryResponse(BaseModel):
    """Transaction history with pagination"""
    total: int
    page: int
    page_size: int
    items: list[TransactionResponse]


class ExpiringPointsResponse(BaseModel):
    """Points expiring soon"""
    customer_id: int
    points_expiring_30days: int
    points_expiring_7days: int
    earliest_expiry_date: Optional[datetime]
