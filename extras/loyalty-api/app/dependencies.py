"""
FastAPI Dependencies for Authentication and Authorization
"""
from fastapi import Depends, HTTPException, status, Security
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import Optional
from app.database import get_db_read
from app.models import Merchant
from app.auth import decode_token
from app.schemas import TokenPayload

# HTTP Bearer security scheme
security = HTTPBearer()


async def get_current_token(
    credentials: HTTPAuthorizationCredentials = Security(security)
) -> TokenPayload:
    """
    Extract and validate JWT token from Authorization header
    
    Returns:
        TokenPayload with user information
    
    Raises:
        HTTPException: If token is invalid
    """
    token = credentials.credentials
    payload = decode_token(token)
    
    # Validate required fields
    if "sub" not in payload or "role" not in payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token payload"
        )
    
    return TokenPayload(**payload)


async def require_merchant(
    token: TokenPayload = Depends(get_current_token),
    db: AsyncSession = Depends(get_db_read)
) -> int:
    """
    Require merchant authentication
    
    Returns:
        merchant_id
    
    Raises:
        HTTPException: If not merchant or merchant not found
    """
    if token.role != "merchant":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Merchant access required"
        )
    
    merchant_id = int(token.sub)
    
    # Verify merchant exists and is active
    stmt = select(Merchant).where(
        Merchant.merchant_id == merchant_id,
        Merchant.is_active == True
    )
    result = await db.execute(stmt)
    merchant = result.scalar_one_or_none()
    
    if not merchant:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Merchant not found or inactive"
        )
    
    return merchant_id


async def require_admin(
    token: TokenPayload = Depends(get_current_token)
) -> str:
    """
    Require admin authentication
    
    Returns:
        admin_id
    
    Raises:
        HTTPException: If not admin
    """
    if token.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required"
        )
    
    return token.sub


async def get_optional_merchant(
    credentials: Optional[HTTPAuthorizationCredentials] = Security(security, auto_error=False),
    db: AsyncSession = Depends(get_db_read)
) -> Optional[int]:
    """
    Optional merchant authentication
    Returns merchant_id if authenticated, None otherwise
    """
    if not credentials:
        return None
    
    try:
        token = credentials.credentials
        payload = decode_token(token)
        
        if payload.get("role") != "merchant":
            return None
        
        merchant_id = int(payload["sub"])
        
        # Verify merchant is active
        stmt = select(Merchant).where(
            Merchant.merchant_id == merchant_id,
            Merchant.is_active == True
        )
        result = await db.execute(stmt)
        merchant = result.scalar_one_or_none()
        
        return merchant_id if merchant else None
    except Exception:
        return None


# Rate limiting dependency (placeholder - implement with Redis)
async def rate_limit_check(merchant_id: int = Depends(require_merchant)):
    """
    Check rate limit for merchant
    TODO: Implement with Redis
    """
    # Implementation with Redis would go here
    pass
