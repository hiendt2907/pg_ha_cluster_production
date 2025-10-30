"""
Member Tier Router
GET /api/v1/member/tier/current - Get current tier status
GET /api/v1/member/tier/progress - Get tier upgrade progress
GET /api/v1/member/tier/benefits - Get tier benefits
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_

from app.database import get_db_read
from app.models import Customer, CustomerTier, MembershipTier, BalanceCache
from app.schemas.tiers import (
    CustomerTierResponse,
    MembershipTierResponse,
    TierProgressResponse,
)
from app.dependencies import get_current_member


router = APIRouter(prefix="/api/v1/member/tier", tags=["Member Tier"])


@router.get("/current", response_model=CustomerTierResponse)
async def get_current_tier(
    current_member: Customer = Depends(get_current_member),
    db: AsyncSession = Depends(get_db_read)
):
    """
    Get member's current tier status
    """
    # Get customer tier with tier details
    result = await db.execute(
        select(CustomerTier, MembershipTier)
        .outerjoin(MembershipTier, CustomerTier.current_tier_id == MembershipTier.tier_id)
        .where(CustomerTier.customer_id == current_member.customer_id)
    )
    tier_data = result.first()
    
    if not tier_data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tier information not found"
        )
    
    customer_tier, current_tier = tier_data
    
    # Get next tier if exists
    next_tier = None
    if customer_tier.next_tier_id:
        next_tier_result = await db.execute(
            select(MembershipTier).where(MembershipTier.tier_id == customer_tier.next_tier_id)
        )
        next_tier = next_tier_result.scalar_one_or_none()
    
    # Get lifetime points
    balance_result = await db.execute(
        select(BalanceCache).where(BalanceCache.customer_id == current_member.customer_id)
    )
    balance = balance_result.scalar_one_or_none()
    lifetime_points = balance.total_earned if balance else 0
    
    return CustomerTierResponse(
        customer_id=customer_tier.customer_id,
        current_tier=MembershipTierResponse(
            tier_id=current_tier.tier_id,
            merchant_id=current_tier.merchant_id,
            name=current_tier.name,
            display_order=current_tier.display_order,
            min_points_lifetime=current_tier.min_points_lifetime,
            benefits=current_tier.benefits,
            icon_url=current_tier.icon_url,
            color_hex=current_tier.color_hex,
            description=current_tier.description,
        ) if current_tier else None,
        next_tier=MembershipTierResponse(
            tier_id=next_tier.tier_id,
            merchant_id=next_tier.merchant_id,
            name=next_tier.name,
            display_order=next_tier.display_order,
            min_points_lifetime=next_tier.min_points_lifetime,
            benefits=next_tier.benefits,
            icon_url=next_tier.icon_url,
            color_hex=next_tier.color_hex,
            description=next_tier.description,
        ) if next_tier else None,
        points_to_next_tier=customer_tier.points_to_next_tier,
        tier_achieved_at=customer_tier.tier_achieved_at,
        tier_expires_at=customer_tier.tier_expires_at,
        lifetime_points=lifetime_points,
    )


@router.get("/progress", response_model=TierProgressResponse)
async def get_tier_progress(
    current_member: Customer = Depends(get_current_member),
    db: AsyncSession = Depends(get_db_read)
):
    """
    Get tier upgrade progress
    """
    # Get customer tier
    result = await db.execute(
        select(CustomerTier, MembershipTier)
        .outerjoin(MembershipTier, CustomerTier.current_tier_id == MembershipTier.tier_id)
        .where(CustomerTier.customer_id == current_member.customer_id)
    )
    tier_data = result.first()
    
    if not tier_data:
        return TierProgressResponse(
            current_tier_name="No Tier",
            next_tier_name=None,
            progress_percentage=0.0,
            points_to_next=0,
            lifetime_points_earned=0,
        )
    
    customer_tier, current_tier = tier_data
    
    # Get next tier
    next_tier_name = None
    if customer_tier.next_tier_id:
        next_tier_result = await db.execute(
            select(MembershipTier).where(MembershipTier.tier_id == customer_tier.next_tier_id)
        )
        next_tier = next_tier_result.scalar_one_or_none()
        next_tier_name = next_tier.name if next_tier else None
    
    # Get lifetime points
    balance_result = await db.execute(
        select(BalanceCache).where(BalanceCache.customer_id == current_member.customer_id)
    )
    balance = balance_result.scalar_one_or_none()
    lifetime_points = balance.total_earned if balance else 0
    
    # Calculate progress percentage
    progress_percentage = 0.0
    if customer_tier.next_tier_id and customer_tier.points_to_next_tier:
        current_tier_min = current_tier.min_points_lifetime if current_tier else 0
        next_tier_result = await db.execute(
            select(MembershipTier).where(MembershipTier.tier_id == customer_tier.next_tier_id)
        )
        next_tier = next_tier_result.scalar_one_or_none()
        if next_tier:
            points_needed = next_tier.min_points_lifetime - current_tier_min
            points_earned = lifetime_points - current_tier_min
            progress_percentage = (points_earned / points_needed * 100) if points_needed > 0 else 100.0
    
    return TierProgressResponse(
        current_tier_name=current_tier.name if current_tier else "No Tier",
        next_tier_name=next_tier_name,
        progress_percentage=round(progress_percentage, 2),
        points_to_next=customer_tier.points_to_next_tier or 0,
        lifetime_points_earned=lifetime_points,
    )


@router.get("/benefits", response_model=list[MembershipTierResponse])
async def get_tier_benefits(
    current_member: Customer = Depends(get_current_member),
    db: AsyncSession = Depends(get_db_read)
):
    """
    Get all tier levels and their benefits
    """
    result = await db.execute(
        select(MembershipTier).where(
            MembershipTier.merchant_id == current_member.merchant_id
        ).order_by(MembershipTier.display_order)
    )
    tiers = result.scalars().all()
    
    return [
        MembershipTierResponse(
            tier_id=tier.tier_id,
            merchant_id=tier.merchant_id,
            name=tier.name,
            display_order=tier.display_order,
            min_points_lifetime=tier.min_points_lifetime,
            benefits=tier.benefits,
            icon_url=tier.icon_url,
            color_hex=tier.color_hex,
            description=tier.description,
        )
        for tier in tiers
    ]
