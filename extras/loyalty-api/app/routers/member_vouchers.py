"""
Member Vouchers Router
GET /api/v1/member/vouchers/available - Get available vouchers
GET /api/v1/member/vouchers/my-vouchers - Get my voucher redemptions
POST /api/v1/member/vouchers/redeem - Redeem voucher
"""
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, or_, func, desc
from datetime import datetime

from app.database import get_db_read, get_db_write
from app.models import Customer, Voucher, VoucherRedemption
from app.schemas.vouchers import (
    VoucherListResponse,
    VoucherResponse,
    VoucherRedemptionRequest,
    VoucherRedemptionResponse,
    MyVoucherResponse,
)
from app.dependencies import get_current_member


router = APIRouter(prefix="/api/v1/member/vouchers", tags=["Member Vouchers"])


@router.get("/available", response_model=VoucherListResponse)
async def get_available_vouchers(
    current_member: Customer = Depends(get_current_member),
    db: AsyncSession = Depends(get_db_read)
):
    """
    Get all available vouchers for current member
    """
    now = datetime.utcnow()
    
    result = await db.execute(
        select(Voucher).where(
            and_(
                Voucher.merchant_id == current_member.merchant_id,
                Voucher.status == "active",
                Voucher.valid_from <= now,
                Voucher.valid_until >= now,
                or_(
                    Voucher.usage_limit.is_(None),
                    Voucher.usage_count < Voucher.usage_limit
                )
            )
        ).order_by(desc(Voucher.created_at))
    )
    vouchers = result.scalars().all()
    
    voucher_list = [
        VoucherResponse(
            voucher_id=v.voucher_id,
            merchant_id=v.merchant_id,
            code=v.code,
            type=v.type.value,
            value=float(v.value),
            min_purchase_amount=float(v.min_purchase_amount),
            max_discount_amount=float(v.max_discount_amount) if v.max_discount_amount else None,
            usage_limit=v.usage_limit,
            usage_count=v.usage_count,
            valid_from=v.valid_from,
            valid_until=v.valid_until,
            status=v.status,
            is_available=True,
            can_use=True,
        )
        for v in vouchers
    ]
    
    return VoucherListResponse(
        total=len(voucher_list),
        items=voucher_list,
    )


@router.post("/redeem", response_model=VoucherRedemptionResponse, status_code=status.HTTP_201_CREATED)
async def redeem_voucher(
    payload: VoucherRedemptionRequest,
    current_member: Customer = Depends(get_current_member),
    db: AsyncSession = Depends(get_db_write)
):
    """
    Redeem voucher for a purchase
    
    Validates:
    - Voucher exists and active
    - Within validity period
    - Usage limit not exceeded
    - Purchase amount meets minimum
    """
    # 1. Find voucher
    result = await db.execute(
        select(Voucher).where(
            and_(
                Voucher.code == payload.voucher_code,
                Voucher.merchant_id == current_member.merchant_id
            )
        )
    )
    voucher = result.scalar_one_or_none()
    
    if not voucher:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Voucher not found"
        )
    
    # 2. Validate status
    if voucher.status != "active":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Voucher is not active"
        )
    
    # 3. Check validity period
    now = datetime.utcnow()
    if now < voucher.valid_from or now > voucher.valid_until:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Voucher is not valid at this time"
        )
    
    # 4. Check usage limit
    if voucher.usage_limit and voucher.usage_count >= voucher.usage_limit:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Voucher usage limit exceeded"
        )
    
    # 5. Check minimum purchase amount
    if payload.purchase_amount < float(voucher.min_purchase_amount):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Purchase amount must be at least {voucher.min_purchase_amount}"
        )
    
    # 6. Calculate discount
    if voucher.type == "percentage":
        discount = payload.purchase_amount * (float(voucher.value) / 100)
    else:  # fixed
        discount = float(voucher.value)
    
    # Apply max discount limit
    if voucher.max_discount_amount:
        discount = min(discount, float(voucher.max_discount_amount))
    
    # 7. Create redemption record
    redemption = VoucherRedemption(
        voucher_id=voucher.voucher_id,
        customer_id=current_member.customer_id,
        order_reference=payload.order_reference,
        discount_amount=discount,
    )
    
    # 8. Increment usage count
    voucher.usage_count += 1
    
    db.add(redemption)
    await db.commit()
    await db.refresh(redemption)
    
    return VoucherRedemptionResponse(
        redemption_id=redemption.redemption_id,
        voucher_id=redemption.voucher_id,
        voucher_code=voucher.code,
        discount_amount=float(redemption.discount_amount),
        order_reference=redemption.order_reference,
        redeemed_at=redemption.redeemed_at,
    )


@router.get("/my-vouchers", response_model=MyVoucherResponse)
async def get_my_vouchers(
    current_member: Customer = Depends(get_current_member),
    db: AsyncSession = Depends(get_db_read)
):
    """
    Get member's voucher redemption history
    """
    result = await db.execute(
        select(VoucherRedemption, Voucher.code)
        .join(Voucher, VoucherRedemption.voucher_id == Voucher.voucher_id)
        .where(VoucherRedemption.customer_id == current_member.customer_id)
        .order_by(desc(VoucherRedemption.redeemed_at))
    )
    redemptions = result.all()
    
    items = [
        VoucherRedemptionResponse(
            redemption_id=redemption.redemption_id,
            voucher_id=redemption.voucher_id,
            voucher_code=code,
            discount_amount=float(redemption.discount_amount),
            order_reference=redemption.order_reference,
            redeemed_at=redemption.redeemed_at,
        )
        for redemption, code in redemptions
    ]
    
    return MyVoucherResponse(
        total_redeemed=len(items),
        items=items,
    )
