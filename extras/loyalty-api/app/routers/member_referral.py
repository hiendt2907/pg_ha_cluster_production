"""
Member Referral Router
GET /api/v1/member/referral/my-code - Get my referral code
GET /api/v1/member/referral/stats - Get referral statistics
"""
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, func

from app.database import get_db_read
from app.models import Customer, Referral
from app.schemas.referrals import (
    ReferralCodeResponse,
    ReferralStatsResponse,
    ReferralDetailResponse,
)
from app.dependencies import get_current_member


router = APIRouter(prefix="/api/v1/member/referral", tags=["Member Referral"])


@router.get("/my-code", response_model=ReferralCodeResponse)
async def get_my_referral_code(
    current_member: Customer = Depends(get_current_member),
    db: AsyncSession = Depends(get_db_read)
):
    """
    Get member's referral code
    """
    result = await db.execute(
        select(Referral).where(
            and_(
                Referral.referrer_customer_id == current_member.customer_id,
                Referral.referred_customer_id.is_(None)
            )
        ).limit(1)
    )
    referral = result.scalar_one_or_none()
    
    if not referral:
        return ReferralCodeResponse(
            referral_code="N/A",
            referrer_customer_id=current_member.customer_id,
            created_at=current_member.created_at,
        )
    
    return ReferralCodeResponse(
        referral_code=referral.referral_code,
        referrer_customer_id=referral.referrer_customer_id,
        created_at=referral.created_at,
    )


@router.get("/stats", response_model=ReferralStatsResponse)
async def get_referral_stats(
    current_member: Customer = Depends(get_current_member),
    db: AsyncSession = Depends(get_db_read)
):
    """
    Get member's referral statistics
    """
    # Get all referrals where member is referrer
    result = await db.execute(
        select(Referral, Customer.full_name)
        .outerjoin(Customer, Referral.referred_customer_id == Customer.customer_id)
        .where(Referral.referrer_customer_id == current_member.customer_id)
    )
    referrals = result.all()
    
    # Calculate stats
    total = len(referrals)
    completed = sum(1 for r, _ in referrals if r.status == "completed")
    pending = sum(1 for r, _ in referrals if r.status == "pending")
    
    # Calculate total points earned from referrals
    total_points = sum(
        r.referrer_reward_points or 0 
        for r, _ in referrals 
        if r.status == "completed" and r.rewarded_at
    )
    
    # Get referral code
    my_code = "N/A"
    for r, _ in referrals:
        if r.referred_customer_id is None:
            my_code = r.referral_code
            break
    
    # Build detailed list
    referral_details = [
        ReferralDetailResponse(
            referral_id=r.referral_id,
            merchant_id=r.merchant_id,
            referrer_customer_id=r.referrer_customer_id,
            referred_customer_id=r.referred_customer_id,
            referred_customer_name=name,
            referral_code=r.referral_code,
            status=r.status,
            referrer_reward_points=r.referrer_reward_points,
            referred_reward_points=r.referred_reward_points,
            created_at=r.created_at,
            completed_at=r.completed_at,
            rewarded_at=r.rewarded_at,
        )
        for r, name in referrals
        if r.referred_customer_id is not None  # Exclude self-referral record
    ]
    
    return ReferralStatsResponse(
        total_referrals=total - 1,  # Exclude self-referral
        completed_referrals=completed,
        pending_referrals=pending,
        total_points_earned=total_points,
        referral_code=my_code,
        referrals=referral_details,
    )
