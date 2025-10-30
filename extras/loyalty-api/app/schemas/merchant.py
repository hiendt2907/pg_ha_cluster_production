"""
Merchant Authentication Schemas
"""
from pydantic import BaseModel, EmailStr


class MerchantAuthRequest(BaseModel):
    """Merchant login with API key"""
    merchant_code: str
    api_key: str


class MerchantTokenResponse(BaseModel):
    """JWT token for merchant"""
    access_token: str
    token_type: str = "bearer"
    expires_in: int = 3600


class MerchantInfoResponse(BaseModel):
    """Merchant profile"""
    merchant_id: int
    merchant_code: str
    name: str
    email: EmailStr
    logo_url: str | None
    status: str
    
    class Config:
        from_attributes = True
