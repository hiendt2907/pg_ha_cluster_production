"""
Voucher Management Router
Create and manage voucher campaigns
"""
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, desc
from pydantic import BaseModel
from typing import Optional
from datetime import datetime
import secrets
import string

from app.database import get_db_read, get_db_write
from app.models import Voucher
from admin_portal.auth import get_current_admin_user, AdminUser

router = APIRouter(prefix="/admin/vouchers", tags=["Admin - Vouchers"])


class VoucherCreate(BaseModel):
    merchant_id: int
    code: Optional[str] = None  # Auto-generate if not provided
    type: str  # "percentage" or "fixed"
    value: float
    min_purchase_amount: float = 0
    max_discount_amount: Optional[float] = None
    usage_limit: Optional[int] = None
    valid_from: datetime
    valid_until: datetime
    metadata: Optional[dict] = None


class VoucherUpdate(BaseModel):
    type: Optional[str] = None
    value: Optional[float] = None
    min_purchase_amount: Optional[float] = None
    max_discount_amount: Optional[float] = None
    usage_limit: Optional[int] = None
    valid_from: Optional[datetime] = None
    valid_until: Optional[datetime] = None
    status: Optional[str] = None
    metadata: Optional[dict] = None


def generate_voucher_code(length: int = 8) -> str:
    """Generate random voucher code"""
    chars = string.ascii_uppercase + string.digits
    return ''.join(secrets.choice(chars) for _ in range(length))


@router.post("/", status_code=status.HTTP_201_CREATED)
async def create_voucher(
    payload: VoucherCreate,
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_write)
):
    """
    Create voucher campaign
    """
    # Generate code if not provided
    code = payload.code
    if not code:
        # Try up to 10 times to get unique code
        for _ in range(10):
            code = generate_voucher_code()
            result = await db.execute(
                select(Voucher).where(Voucher.code == code)
            )
            if not result.scalar_one_or_none():
                break
        else:
            raise HTTPException(
                status_code=500,
                detail="Failed to generate unique voucher code"
            )
    else:
        # Check if code exists
        result = await db.execute(
            select(Voucher).where(Voucher.code == code)
        )
        if result.scalar_one_or_none():
            raise HTTPException(
                status_code=400,
                detail="Voucher code already exists"
            )
    
    # Validate type
    if payload.type not in ["percentage", "fixed"]:
        raise HTTPException(
            status_code=400,
            detail="Type must be 'percentage' or 'fixed'"
        )
    
    # Create voucher
    voucher = Voucher(
        merchant_id=payload.merchant_id,
        code=code,
        type=payload.type,
        value=payload.value,
        min_purchase_amount=payload.min_purchase_amount,
        max_discount_amount=payload.max_discount_amount,
        usage_limit=payload.usage_limit,
        valid_from=payload.valid_from,
        valid_until=payload.valid_until,
        metadata=payload.metadata or {},
    )
    
    db.add(voucher)
    await db.commit()
    await db.refresh(voucher)
    
    return voucher


@router.get("/")
async def list_vouchers(
    merchant_id: Optional[int] = None,
    status_filter: Optional[str] = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_read)
):
    """
    List vouchers with filters
    """
    query = select(Voucher)
    
    filters = []
    if merchant_id:
        filters.append(Voucher.merchant_id == merchant_id)
    if status_filter:
        filters.append(Voucher.status == status_filter)
    
    if filters:
        from sqlalchemy import and_
        query = query.where(and_(*filters))
    
    # Count
    count_query = select(func.count()).select_from(Voucher)
    if filters:
        count_query = count_query.where(and_(*filters))
    count_result = await db.execute(count_query)
    total = count_result.scalar()
    
    # Paginate
    offset = (page - 1) * page_size
    result = await db.execute(
        query.order_by(desc(Voucher.created_at))
        .limit(page_size)
        .offset(offset)
    )
    vouchers = result.scalars().all()
    
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": vouchers
    }


@router.get("/{voucher_id}")
async def get_voucher(
    voucher_id: int,
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_read)
):
    """Get voucher detail"""
    result = await db.execute(
        select(Voucher).where(Voucher.voucher_id == voucher_id)
    )
    voucher = result.scalar_one_or_none()
    
    if not voucher:
        raise HTTPException(status_code=404, detail="Voucher not found")
    
    # Get redemption stats
    from app.models import VoucherRedemption
    redemption_result = await db.execute(
        select(func.count(), func.sum(VoucherRedemption.discount_amount))
        .where(VoucherRedemption.voucher_id == voucher_id)
    )
    redemption_count, total_discount = redemption_result.first()
    
    return {
        **voucher.__dict__,
        "redemption_count": redemption_count or 0,
        "total_discount_given": float(total_discount or 0)
    }


@router.put("/{voucher_id}")
async def update_voucher(
    voucher_id: int,
    payload: VoucherUpdate,
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_write)
):
    """Update voucher"""
    result = await db.execute(
        select(Voucher).where(Voucher.voucher_id == voucher_id)
    )
    voucher = result.scalar_one_or_none()
    
    if not voucher:
        raise HTTPException(status_code=404, detail="Voucher not found")
    
    update_data = payload.model_dump(exclude_unset=True)
    
    # Validate type if being updated
    if "type" in update_data and update_data["type"] not in ["percentage", "fixed"]:
        raise HTTPException(
            status_code=400,
            detail="Type must be 'percentage' or 'fixed'"
        )
    
    for field, value in update_data.items():
        setattr(voucher, field, value)
    
    await db.commit()
    await db.refresh(voucher)
    return voucher


@router.post("/bulk-create")
async def bulk_create_vouchers(
    base_code: str,
    count: int = Query(..., ge=1, le=1000),
    merchant_id: int = Query(...),
    type: str = Query(...),
    value: float = Query(...),
    min_purchase_amount: float = 0,
    max_discount_amount: Optional[float] = None,
    usage_limit_per_code: int = 1,
    valid_from: datetime = Query(...),
    valid_until: datetime = Query(...),
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_write)
):
    """
    Bulk create vouchers (e.g., for distribution campaign)
    """
    if type not in ["percentage", "fixed"]:
        raise HTTPException(status_code=400, detail="Type must be 'percentage' or 'fixed'")
    
    created_codes = []
    
    for i in range(count):
        # Generate unique code
        for attempt in range(10):
            code = f"{base_code}{generate_voucher_code(6)}"
            result = await db.execute(
                select(Voucher).where(Voucher.code == code)
            )
            if not result.scalar_one_or_none():
                break
        else:
            continue  # Skip if couldn't generate unique code
        
        voucher = Voucher(
            merchant_id=merchant_id,
            code=code,
            type=type,
            value=value,
            min_purchase_amount=min_purchase_amount,
            max_discount_amount=max_discount_amount,
            usage_limit=usage_limit_per_code,
            valid_from=valid_from,
            valid_until=valid_until,
        )
        db.add(voucher)
        created_codes.append(code)
    
    await db.commit()
    
    return {
        "message": f"Created {len(created_codes)} vouchers",
        "codes": created_codes
    }
