"""
Pydantic Schemas for Request/Response Validation
"""
from pydantic import BaseModel, EmailStr, Field, field_validator
from typing import Optional, List, Dict, Any
from datetime import datetime
from enum import Enum
from decimal import Decimal


# ============================================================================
# Enums
# ============================================================================

class TransactionType(str, Enum):
    """Transaction types"""
    EARN = "EARN"
    BURN = "BURN"
    REFUND = "REFUND"
    EXPIRE = "EXPIRE"
    ADJUST = "ADJUST"


class VoucherType(str, Enum):
    """Voucher types"""
    DISCOUNT_PERCENT = "DISCOUNT_PERCENT"
    DISCOUNT_AMOUNT = "DISCOUNT_AMOUNT"
    FREE_ITEM = "FREE_ITEM"
    CASHBACK = "CASHBACK"


class CustomerStatus(str, Enum):
    """Customer status"""
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"
    CLOSED = "CLOSED"


class VoucherStatus(str, Enum):
    """Voucher status"""
    ACTIVE = "ACTIVE"
    USED = "USED"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"


# ============================================================================
# Customer Schemas
# ============================================================================

class CustomerCreate(BaseModel):
    """Create new customer"""
    external_id: str = Field(..., min_length=1, max_length=100)
    phone_number: Optional[str] = Field(None, max_length=20)
    email: Optional[EmailStr] = None
    full_name: str = Field(..., min_length=1, max_length=255)
    tier_id: Optional[int] = None
    
    @field_validator("phone_number", "email")
    @classmethod
    def check_contact_info(cls, v, info):
        """At least one contact method required"""
        if not v and not info.data.get('email' if info.field_name == 'phone_number' else 'phone_number'):
            raise ValueError("Either phone_number or email must be provided")
        return v


class CustomerUpdate(BaseModel):
    """Update customer"""
    phone_number: Optional[str] = None
    email: Optional[EmailStr] = None
    full_name: Optional[str] = None
    tier_id: Optional[int] = None
    status: Optional[CustomerStatus] = None


class CustomerResponse(BaseModel):
    """Customer response"""
    customer_id: int
    external_id: str
    phone_number: Optional[str]
    email: Optional[str]
    full_name: str
    tier_id: Optional[int]
    current_points: int
    lifetime_points: int
    points_to_expire_30d: int
    status: str
    registered_at: datetime
    last_activity_at: datetime
    
    model_config = {"from_attributes": True}


class CustomerBalance(BaseModel):
    """Customer balance info"""
    customer_id: int
    current_points: int
    lifetime_points: int
    points_to_expire_30d: int


# ============================================================================
# Point Transaction Schemas
# ============================================================================

class PointEarnRequest(BaseModel):
    """Earn points request"""
    customer_id: int = Field(..., gt=0)
    points: int = Field(..., gt=0)
    order_id: str = Field(..., min_length=1, max_length=100)
    reference_id: Optional[str] = Field(None, max_length=100)
    description: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None
    expiry_months: int = Field(12, ge=1, le=60)


class PointBurnRequest(BaseModel):
    """Burn (redeem) points request"""
    customer_id: int = Field(..., gt=0)
    points: int = Field(..., gt=0)
    order_id: str = Field(..., min_length=1, max_length=100)
    reference_id: Optional[str] = Field(None, max_length=100)
    description: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None


class PointRefundRequest(BaseModel):
    """Refund points request"""
    customer_id: int = Field(..., gt=0)
    points: int = Field(..., gt=0)
    original_order_id: str = Field(..., min_length=1, max_length=100)
    reference_id: Optional[str] = Field(None, max_length=100)
    description: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None
    expiry_months: int = Field(12, ge=1, le=60)


class TransactionResponse(BaseModel):
    """Transaction response"""
    transaction_id: int
    customer_id: int
    transaction_type: str
    points: int
    balance_after: int
    order_id: Optional[str]
    reference_id: Optional[str]
    description: Optional[str]
    created_at: datetime
    expires_at: Optional[datetime]
    
    model_config = {"from_attributes": True}


class TransactionHistory(BaseModel):
    """Transaction history with pagination"""
    total: int
    page: int
    page_size: int
    transactions: List[TransactionResponse]


# ============================================================================
# Voucher Schemas
# ============================================================================

class VoucherTemplateCreate(BaseModel):
    """Create voucher template"""
    template_code: str = Field(..., min_length=1, max_length=50)
    template_name: str = Field(..., min_length=1, max_length=255)
    voucher_type: VoucherType
    discount_value: Decimal = Field(..., gt=0)
    max_discount_amount: Optional[Decimal] = None
    valid_from: datetime
    valid_until: datetime
    min_order_amount: Decimal = Field(0, ge=0)
    max_usage_per_customer: int = Field(1, ge=1)
    total_quantity: Optional[int] = Field(None, gt=0)
    applicable_tiers: Optional[List[int]] = None
    applicable_categories: Optional[Dict[str, Any]] = None
    terms_and_conditions: Optional[str] = None


class VoucherTemplateResponse(BaseModel):
    """Voucher template response"""
    template_id: int
    template_code: str
    template_name: str
    voucher_type: str
    discount_value: Decimal
    max_discount_amount: Optional[Decimal]
    valid_from: datetime
    valid_until: datetime
    total_quantity: Optional[int]
    issued_count: int
    is_active: bool
    
    model_config = {"from_attributes": True}


class VoucherIssueRequest(BaseModel):
    """Issue voucher to customer"""
    customer_id: int = Field(..., gt=0)
    template_id: int = Field(..., gt=0)
    custom_code: Optional[str] = Field(None, max_length=50)
    valid_from: Optional[datetime] = None
    valid_until: Optional[datetime] = None


class VoucherResponse(BaseModel):
    """Customer voucher response"""
    voucher_id: int
    voucher_code: str
    template_id: int
    customer_id: int
    status: str
    valid_from: datetime
    valid_until: datetime
    used_at: Optional[datetime]
    issued_at: datetime
    
    model_config = {"from_attributes": True}


class VoucherUseRequest(BaseModel):
    """Use voucher"""
    voucher_code: str = Field(..., min_length=1, max_length=50)
    order_id: str = Field(..., min_length=1, max_length=100)


# ============================================================================
# Merchant API Schemas
# ============================================================================

class MerchantCreate(BaseModel):
    """Create merchant account"""
    merchant_code: str = Field(..., min_length=3, max_length=50)
    merchant_name: str = Field(..., min_length=1, max_length=255)
    callback_url: Optional[str] = Field(None, max_length=500)
    allowed_ips: Optional[List[str]] = None
    rate_limit_per_minute: int = Field(100, ge=10, le=1000)


class MerchantResponse(BaseModel):
    """Merchant response"""
    merchant_id: int
    merchant_code: str
    merchant_name: str
    api_key: str
    is_active: bool
    created_at: datetime
    
    model_config = {"from_attributes": True}


class MerchantCredentials(BaseModel):
    """Merchant credentials (returned once after creation)"""
    merchant_id: int
    merchant_code: str
    api_key: str
    api_secret: str  # Only returned once!


# ============================================================================
# Authentication Schemas
# ============================================================================

class MerchantAuthRequest(BaseModel):
    """Merchant authentication"""
    api_key: str = Field(..., min_length=1)
    api_secret: str = Field(..., min_length=1)


class TokenResponse(BaseModel):
    """JWT token response"""
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class TokenPayload(BaseModel):
    """JWT token payload"""
    sub: str  # merchant_id or admin_id
    role: str  # merchant, admin
    merchant_code: Optional[str] = None
    exp: int


# ============================================================================
# Response Wrappers
# ============================================================================

class SuccessResponse(BaseModel):
    """Generic success response"""
    success: bool = True
    message: str
    data: Optional[Any] = None


class ErrorResponse(BaseModel):
    """Generic error response"""
    success: bool = False
    error: str
    details: Optional[Dict[str, Any]] = None


class PaginationParams(BaseModel):
    """Pagination parameters"""
    page: int = Field(1, ge=1)
    page_size: int = Field(20, ge=1, le=100)


# ============================================================================
# Batch Operations
# ============================================================================

class BulkEarnRequest(BaseModel):
    """Bulk earn points"""
    transactions: List[PointEarnRequest] = Field(..., min_length=1, max_length=100)


class BulkEarnResponse(BaseModel):
    """Bulk earn response"""
    success: bool
    processed: int
    failed: int
    results: List[Dict[str, Any]]
