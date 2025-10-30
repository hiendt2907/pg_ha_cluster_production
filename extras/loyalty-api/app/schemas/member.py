"""
Member (Customer) Authentication & Profile Schemas
"""
from pydantic import BaseModel, EmailStr, Field, validator
from typing import Optional
from datetime import datetime


class MemberRegisterRequest(BaseModel):
    """Member registration payload"""
    phone: str = Field(..., pattern=r"^\+?[0-9]{10,15}$", description="Phone number with optional country code")
    email: Optional[EmailStr] = None
    password: str = Field(..., min_length=8, max_length=100, description="Password (min 8 chars)")
    full_name: str = Field(..., min_length=2, max_length=255)
    date_of_birth: Optional[datetime] = None
    gender: Optional[str] = Field(None, pattern=r"^(male|female|other)$")
    merchant_code: str = Field(..., description="Merchant code for multi-tenant")
    referral_code: Optional[str] = None  # If referred by someone


class MemberLoginRequest(BaseModel):
    """Member login payload"""
    phone_or_email: str = Field(..., description="Phone number or email")
    password: str = Field(..., min_length=8, max_length=100)
    merchant_code: str


class MemberProfileUpdateRequest(BaseModel):
    """Update member profile"""
    full_name: Optional[str] = Field(None, min_length=2, max_length=255)
    email: Optional[EmailStr] = None
    date_of_birth: Optional[datetime] = None
    gender: Optional[str] = Field(None, pattern=r"^(male|female|other)$")
    avatar_url: Optional[str] = None


class TokenResponse(BaseModel):
    """JWT token response"""
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int = 3600  # seconds


class RefreshTokenRequest(BaseModel):
    """Refresh access token"""
    refresh_token: str


class MemberProfileResponse(BaseModel):
    """Member profile data"""
    customer_id: int
    phone: str
    email: Optional[str]
    full_name: str
    avatar_url: Optional[str]
    date_of_birth: Optional[datetime]
    gender: Optional[str]
    is_email_verified: bool
    is_phone_verified: bool
    created_at: datetime
    
    # Current tier info
    current_tier: Optional[str] = None
    available_points: int = 0
    
    class Config:
        from_attributes = True
