"""
Analytics Router
Reports, dashboards, and statistics
"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, desc, and_
from pydantic import BaseModel
from datetime import datetime, timedelta
from typing import Optional

from app.database import get_db_read
from app.models import (
    DailySummary, PointTransactionTemp, Customer, 
    RewardRedemption, VoucherRedemption, BalanceCache
)
from admin_portal.auth import get_current_admin_user, AdminUser

router = APIRouter(prefix="/admin/analytics", tags=["Admin - Analytics"])


class DailySummaryResponse(BaseModel):
    summary_date: str
    total_earned: int
    total_burned: int
    total_expired: int
    active_customers: int
    new_customers: int
    net_points: int


class TopCustomer(BaseModel):
    customer_id: int
    external_customer_id: str
    full_name: Optional[str]
    total_earned: int
    available_points: int


class RedemptionStats(BaseModel):
    total_redemptions: int
    total_points_spent: int
    average_points_per_redemption: float
    top_rewards: list[dict]


@router.get("/daily-summary")
async def get_daily_summary(
    merchant_id: int = Query(...),
    start_date: datetime = Query(...),
    end_date: datetime = Query(...),
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_read)
):
    """
    Get daily summary reports for date range
    """
    result = await db.execute(
        select(DailySummary).where(
            and_(
                DailySummary.merchant_id == merchant_id,
                DailySummary.summary_date >= start_date,
                DailySummary.summary_date <= end_date
            )
        ).order_by(DailySummary.summary_date)
    )
    summaries = result.scalars().all()
    
    return [
        DailySummaryResponse(
            summary_date=s.summary_date.isoformat(),
            total_earned=s.total_earned,
            total_burned=s.total_burned,
            total_expired=s.total_expired,
            active_customers=s.active_customers,
            new_customers=s.new_customers,
            net_points=s.total_earned - s.total_burned - s.total_expired
        )
        for s in summaries
    ]


@router.get("/overview")
async def get_overview(
    merchant_id: int = Query(...),
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_read)
):
    """
    Get overall statistics for merchant
    """
    # Total customers
    customers_result = await db.execute(
        select(func.count()).select_from(Customer).where(
            Customer.merchant_id == merchant_id
        )
    )
    total_customers = customers_result.scalar()
    
    # Active customers (last 30 days)
    days_30_ago = datetime.utcnow() - timedelta(days=30)
    active_result = await db.execute(
        select(func.count(func.distinct(BalanceCache.customer_id))).where(
            and_(
                BalanceCache.merchant_id == merchant_id,
                BalanceCache.last_tx_at >= days_30_ago
            )
        )
    )
    active_customers = active_result.scalar()
    
    # Total points outstanding
    points_result = await db.execute(
        select(func.sum(BalanceCache.available_points)).where(
            BalanceCache.merchant_id == merchant_id
        )
    )
    total_points = points_result.scalar() or 0
    
    # Lifetime stats
    lifetime_result = await db.execute(
        select(
            func.sum(BalanceCache.total_earned),
            func.sum(BalanceCache.total_burned)
        ).where(BalanceCache.merchant_id == merchant_id)
    )
    lifetime_earned, lifetime_burned = lifetime_result.first()
    
    # Today's transactions
    today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    today_result = await db.execute(
        select(
            func.count(),
            func.sum(PointTransactionTemp.points).filter(PointTransactionTemp.points > 0),
            func.sum(PointTransactionTemp.points).filter(PointTransactionTemp.points < 0)
        ).where(
            and_(
                PointTransactionTemp.merchant_id == merchant_id,
                PointTransactionTemp.created_at >= today_start
            )
        )
    )
    today_txs, today_earned, today_burned = today_result.first()
    
    return {
        "total_customers": total_customers,
        "active_customers_30d": active_customers,
        "total_points_outstanding": int(total_points),
        "lifetime_earned": int(lifetime_earned or 0),
        "lifetime_burned": int(abs(lifetime_burned or 0)),
        "today": {
            "transactions": today_txs or 0,
            "earned": int(today_earned or 0),
            "burned": int(abs(today_burned or 0))
        }
    }


@router.get("/top-customers")
async def get_top_customers(
    merchant_id: int = Query(...),
    metric: str = Query("earned", regex="^(earned|balance)$"),
    limit: int = Query(10, ge=1, le=100),
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_read)
):
    """
    Get top customers by earned points or balance
    """
    order_by = (
        desc(BalanceCache.total_earned) if metric == "earned" 
        else desc(BalanceCache.available_points)
    )
    
    result = await db.execute(
        select(Customer, BalanceCache).join(
            BalanceCache, Customer.customer_id == BalanceCache.customer_id
        ).where(
            Customer.merchant_id == merchant_id
        ).order_by(order_by).limit(limit)
    )
    
    customers = result.all()
    
    return [
        TopCustomer(
            customer_id=customer.customer_id,
            external_customer_id=customer.external_customer_id,
            full_name=customer.full_name,
            total_earned=balance.total_earned,
            available_points=balance.available_points
        )
        for customer, balance in customers
    ]


@router.get("/redemption-stats")
async def get_redemption_stats(
    merchant_id: int = Query(...),
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_read)
):
    """
    Get reward redemption statistics
    """
    # Build filters
    filters = [RewardRedemption.merchant_id == merchant_id]
    if start_date:
        filters.append(RewardRedemption.redeemed_at >= start_date)
    if end_date:
        filters.append(RewardRedemption.redeemed_at <= end_date)
    
    # Overall stats
    overall_result = await db.execute(
        select(
            func.count(),
            func.sum(RewardRedemption.points_spent),
            func.avg(RewardRedemption.points_spent)
        ).where(and_(*filters))
    )
    count, total_points, avg_points = overall_result.first()
    
    # Top rewards
    from app.models import RewardItem
    top_rewards_result = await db.execute(
        select(
            RewardItem.name,
            func.count().label("redemptions"),
            func.sum(RewardRedemption.points_spent).label("total_points")
        ).join(
            RewardRedemption, RewardItem.reward_id == RewardRedemption.reward_id
        ).where(
            and_(*filters)
        ).group_by(RewardItem.name)
        .order_by(desc("redemptions"))
        .limit(10)
    )
    top_rewards = [
        {
            "reward_name": name,
            "redemptions": redemptions,
            "total_points": int(total_points)
        }
        for name, redemptions, total_points in top_rewards_result
    ]
    
    return RedemptionStats(
        total_redemptions=count or 0,
        total_points_spent=int(total_points or 0),
        average_points_per_redemption=float(avg_points or 0),
        top_rewards=top_rewards
    )


@router.get("/voucher-stats")
async def get_voucher_stats(
    merchant_id: int = Query(...),
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_read)
):
    """
    Get voucher redemption statistics
    """
    from app.models import Voucher
    
    result = await db.execute(
        select(
            Voucher.code,
            Voucher.type,
            Voucher.value,
            Voucher.usage_limit,
            func.count(VoucherRedemption.redemption_id).label("used"),
            func.sum(VoucherRedemption.discount_amount).label("total_discount")
        ).outerjoin(
            VoucherRedemption, Voucher.voucher_id == VoucherRedemption.voucher_id
        ).where(
            Voucher.merchant_id == merchant_id
        ).group_by(
            Voucher.voucher_id, Voucher.code, Voucher.type, Voucher.value, Voucher.usage_limit
        ).order_by(desc("used"))
        .limit(20)
    )
    
    vouchers = [
        {
            "code": code,
            "type": type_,
            "value": float(value),
            "usage_limit": usage_limit,
            "used": used or 0,
            "total_discount": float(total_discount or 0),
            "usage_rate": round((used or 0) / max(usage_limit or 1, 1) * 100, 2)
        }
        for code, type_, value, usage_limit, used, total_discount in result
    ]
    
    return vouchers
