"""
Merchant Management Router
CRUD operations for merchants, API key generation
"""
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, update
from pydantic import BaseModel, EmailStr
from typing import Optional
import secrets
import hashlib

from app.database import get_db_read, get_db_write
from app.models import Merchant
from admin_portal.auth import get_current_admin_user, AdminUser

router = APIRouter(prefix="/admin/merchants", tags=["Admin - Merchants"])


class MerchantCreate(BaseModel):
    merchant_code: str
    name: str
    email: EmailStr
    logo_url: Optional[str] = None
    config: Optional[dict] = None


class MerchantUpdate(BaseModel):
    name: Optional[str] = None
    email: Optional[EmailStr] = None
    logo_url: Optional[str] = None
    status: Optional[str] = None
    config: Optional[dict] = None


class MerchantResponse(BaseModel):
    merchant_id: int
    merchant_code: str
    name: str
    email: str
    logo_url: Optional[str]
    status: str
    config: dict
    created_at: str
    
    class Config:
        from_attributes = True


class MerchantWithAPIKey(MerchantResponse):
    api_key: str  # Only returned on creation


class MerchantListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[MerchantResponse]


@router.post("/", response_model=MerchantWithAPIKey, status_code=status.HTTP_201_CREATED)
async def create_merchant(
    payload: MerchantCreate,
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_write)
):
    """
    Create new merchant with auto-generated API key
    """
    # Check if merchant_code exists
    result = await db.execute(
        select(Merchant).where(Merchant.merchant_code == payload.merchant_code)
    )
    if result.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Merchant code already exists"
        )
    
    # Generate API key
    api_key = secrets.token_urlsafe(32)
    api_key_hash = hashlib.sha256(api_key.encode()).hexdigest()
    
    # Create merchant
    merchant = Merchant(
        merchant_code=payload.merchant_code,
        name=payload.name,
        email=payload.email,
        api_key_hash=api_key_hash,
        logo_url=payload.logo_url,
        config=payload.config or {},
        status="active",
    )
    
    db.add(merchant)
    await db.commit()
    await db.refresh(merchant)
    
    return MerchantWithAPIKey(
        merchant_id=merchant.merchant_id,
        merchant_code=merchant.merchant_code,
        name=merchant.name,
        email=merchant.email,
        logo_url=merchant.logo_url,
        status=merchant.status,
        config=merchant.config,
        created_at=merchant.created_at.isoformat(),
        api_key=api_key,  # Return plain API key (only on creation)
    )


@router.get("/", response_model=MerchantListResponse)
async def list_merchants(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: Optional[str] = None,
    status_filter: Optional[str] = Query(None, alias="status"),
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_read)
):
    """
    List all merchants with pagination and search
    """
    query = select(Merchant)
    
    if search:
        search_pattern = f"%{search}%"
        query = query.where(
            (Merchant.merchant_code.ilike(search_pattern)) |
            (Merchant.name.ilike(search_pattern)) |
            (Merchant.email.ilike(search_pattern))
        )
    
    if status_filter:
        query = query.where(Merchant.status == status_filter)
    
    # Count total
    count_result = await db.execute(
        select(func.count()).select_from(Merchant)
    )
    total = count_result.scalar()
    
    # Get paginated results
    offset = (page - 1) * page_size
    result = await db.execute(
        query.order_by(Merchant.created_at.desc())
        .limit(page_size)
        .offset(offset)
    )
    merchants = result.scalars().all()
    
    return MerchantListResponse(
        total=total,
        page=page,
        page_size=page_size,
        items=[
            MerchantResponse(
                merchant_id=m.merchant_id,
                merchant_code=m.merchant_code,
                name=m.name,
                email=m.email,
                logo_url=m.logo_url,
                status=m.status,
                config=m.config,
                created_at=m.created_at.isoformat(),
            )
            for m in merchants
        ]
    )


@router.get("/{merchant_id}", response_model=MerchantResponse)
async def get_merchant(
    merchant_id: int,
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_read)
):
    """
    Get merchant details by ID
    """
    result = await db.execute(
        select(Merchant).where(Merchant.merchant_id == merchant_id)
    )
    merchant = result.scalar_one_or_none()
    
    if not merchant:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Merchant not found"
        )
    
    return MerchantResponse(
        merchant_id=merchant.merchant_id,
        merchant_code=merchant.merchant_code,
        name=merchant.name,
        email=merchant.email,
        logo_url=merchant.logo_url,
        status=merchant.status,
        config=merchant.config,
        created_at=merchant.created_at.isoformat(),
    )


@router.put("/{merchant_id}", response_model=MerchantResponse)
async def update_merchant(
    merchant_id: int,
    payload: MerchantUpdate,
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_write)
):
    """
    Update merchant information
    """
    result = await db.execute(
        select(Merchant).where(Merchant.merchant_id == merchant_id)
    )
    merchant = result.scalar_one_or_none()
    
    if not merchant:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Merchant not found"
        )
    
    # Update fields
    update_data = payload.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(merchant, field, value)
    
    await db.commit()
    await db.refresh(merchant)
    
    return MerchantResponse(
        merchant_id=merchant.merchant_id,
        merchant_code=merchant.merchant_code,
        name=merchant.name,
        email=merchant.email,
        logo_url=merchant.logo_url,
        status=merchant.status,
        config=merchant.config,
        created_at=merchant.created_at.isoformat(),
    )


@router.post("/{merchant_id}/regenerate-api-key", response_model=dict)
async def regenerate_api_key(
    merchant_id: int,
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_write)
):
    """
    Regenerate API key for merchant (use with caution!)
    """
    result = await db.execute(
        select(Merchant).where(Merchant.merchant_id == merchant_id)
    )
    merchant = result.scalar_one_or_none()
    
    if not merchant:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Merchant not found"
        )
    
    # Generate new API key
    new_api_key = secrets.token_urlsafe(32)
    new_api_key_hash = hashlib.sha256(new_api_key.encode()).hexdigest()
    
    merchant.api_key_hash = new_api_key_hash
    await db.commit()
    
    return {
        "message": "API key regenerated successfully",
        "api_key": new_api_key,
        "warning": "Old API key is now invalid. Update merchant integration immediately."
    }
