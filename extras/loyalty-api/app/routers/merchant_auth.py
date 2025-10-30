"""
Merchant Authentication Router
POST /api/v1/merchant/auth - Authenticate with API key, get JWT token
GET /api/v1/merchant/me - Get merchant info
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.database import get_db_read
from app.models import Merchant
from app.schemas.merchant import (
    MerchantAuthRequest,
    MerchantTokenResponse,
    MerchantInfoResponse,
)
from app.auth import verify_api_key, create_access_token
from app.dependencies import get_current_merchant
from app.config import settings


router = APIRouter(prefix="/api/v1/merchant", tags=["Merchant Auth"])


@router.post("/auth", response_model=MerchantTokenResponse)
async def authenticate_merchant(
    payload: MerchantAuthRequest,
    db: AsyncSession = Depends(get_db_read)
):
    """
    Authenticate merchant with merchant_code + API key
    
    Returns JWT access token for subsequent API calls
    """
    # 1. Find merchant by code
    result = await db.execute(
        select(Merchant).where(Merchant.merchant_code == payload.merchant_code)
    )
    merchant = result.scalar_one_or_none()
    
    if not merchant:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials"
        )
    
    # 2. Verify API key
    if not verify_api_key(payload.api_key, merchant.api_key_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials"
        )
    
    # 3. Check merchant status
    if merchant.status != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Merchant account is {merchant.status}"
        )
    
    # 4. Generate JWT
    access_token = create_access_token({"merchant_id": merchant.merchant_id})
    
    return MerchantTokenResponse(
        access_token=access_token,
        expires_in=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


@router.get("/me", response_model=MerchantInfoResponse)
async def get_merchant_info(
    current_merchant: Merchant = Depends(get_current_merchant)
):
    """
    Get current merchant information
    """
    return MerchantInfoResponse(
        merchant_id=current_merchant.merchant_id,
        merchant_code=current_merchant.merchant_code,
        name=current_merchant.name,
        email=current_merchant.email,
        logo_url=current_merchant.logo_url,
        status=current_merchant.status.value,
    )
