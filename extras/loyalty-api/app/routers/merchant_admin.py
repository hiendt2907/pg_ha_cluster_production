"""
Merchant Admin Router
GET /api/v1/merchant/admin/stats - Get merchant statistics
GET /api/v1/merchant/admin/reconciliation-status - Check reconciliation status
GET /api/v1/merchant/admin/customers - List customers
GET /api/v1/merchant/admin/reports/daily - Daily summary report
"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, func, desc
from datetime import datetime, timedelta
from pydantic import BaseModel

from app.database import get_db_read
from app.models import (
    Merchant, Customer, BalanceCache, 
    ReconciliationBatch, DailySummary,
    PointTransactionTemp
)
from app.dependencies import get_current_merchant


router = APIRouter(prefix="/api/v1/merchant/admin", tags=["Merchant Admin"])


class MerchantStatsResponse(BaseModel):
    merchant_id: int
    total_customers: int
    active_customers_30d: int
    total_points_outstanding: int
    total_points_earned_lifetime: int
    total_points_burned_lifetime: int
    pending_transactions: int


class ReconciliationStatusResponse(BaseModel):
    last_batch_id: int | None
    last_batch_status: str | None
    last_batch_time: datetime | None
    pending_transactions: int
    error_transactions: int


class CustomerListItem(BaseModel):
    customer_id: int
    external_customer_id: str
    full_name: str | None
    email: str | None
    phone: str | None
    available_points: int
    total_earned: int
    created_at: datetime
    
    class Config:
        from_attributes = True


class CustomerListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[CustomerListItem]


class DailySummaryResponse(BaseModel):
    summary_date: datetime
    total_earned: int
    total_burned: int
    total_expired: int
    active_customers: int
    new_customers: int
    
    class Config:
        from_attributes = True


@router.get("/stats", response_model=MerchantStatsResponse)
async def get_merchant_stats(
    current_merchant: Merchant = Depends(get_current_merchant),
    db: AsyncSession = Depends(get_db_read)
):
    """
    Get merchant-level statistics
    """
    # Total customers
    total_customers_result = await db.execute(
        select(func.count()).select_from(Customer).where(
            Customer.merchant_id == current_merchant.merchant_id
        )
    )
    total_customers = total_customers_result.scalar()
    
    # Active customers (last 30 days)
    days_30_ago = datetime.utcnow() - timedelta(days=30)
    active_customers_result = await db.execute(
        select(func.count(func.distinct(BalanceCache.customer_id)))
        .select_from(BalanceCache)
        .where(
            and_(
                BalanceCache.merchant_id == current_merchant.merchant_id,
                BalanceCache.last_tx_at >= days_30_ago
            )
        )
    )
    active_customers = active_customers_result.scalar()
    
    # Points outstanding (sum of available_points)
    points_outstanding_result = await db.execute(
        select(func.sum(BalanceCache.available_points)).where(
            BalanceCache.merchant_id == current_merchant.merchant_id
        )
    )
    points_outstanding = points_outstanding_result.scalar() or 0
    
    # Lifetime earned
    lifetime_earned_result = await db.execute(
        select(func.sum(BalanceCache.total_earned)).where(
            BalanceCache.merchant_id == current_merchant.merchant_id
        )
    )
    lifetime_earned = lifetime_earned_result.scalar() or 0
    
    # Lifetime burned
    lifetime_burned_result = await db.execute(
        select(func.sum(BalanceCache.total_burned)).where(
            BalanceCache.merchant_id == current_merchant.merchant_id
        )
    )
    lifetime_burned = lifetime_burned_result.scalar() or 0
    
    # Pending transactions
    pending_result = await db.execute(
        select(func.count()).select_from(PointTransactionTemp).where(
            and_(
                PointTransactionTemp.merchant_id == current_merchant.merchant_id,
                PointTransactionTemp.status == "pending"
            )
        )
    )
    pending = pending_result.scalar()
    
    return MerchantStatsResponse(
        merchant_id=current_merchant.merchant_id,
        total_customers=total_customers,
        active_customers_30d=active_customers,
        total_points_outstanding=int(points_outstanding),
        total_points_earned_lifetime=int(lifetime_earned),
        total_points_burned_lifetime=int(lifetime_burned),
        pending_transactions=pending,
    )


@router.get("/reconciliation-status", response_model=ReconciliationStatusResponse)
async def get_reconciliation_status(
    current_merchant: Merchant = Depends(get_current_merchant),
    db: AsyncSession = Depends(get_db_read)
):
    """
    Check reconciliation status
    """
    # Get latest batch
    result = await db.execute(
        select(ReconciliationBatch)
        .order_by(desc(ReconciliationBatch.created_at))
        .limit(1)
    )
    latest_batch = result.scalar_one_or_none()
    
    # Count pending transactions
    pending_result = await db.execute(
        select(func.count()).select_from(PointTransactionTemp).where(
            and_(
                PointTransactionTemp.merchant_id == current_merchant.merchant_id,
                PointTransactionTemp.status == "pending"
            )
        )
    )
    pending = pending_result.scalar()
    
    # Count error transactions
    error_result = await db.execute(
        select(func.count()).select_from(PointTransactionTemp).where(
            and_(
                PointTransactionTemp.merchant_id == current_merchant.merchant_id,
                PointTransactionTemp.status == "error"
            )
        )
    )
    errors = error_result.scalar()
    
    return ReconciliationStatusResponse(
        last_batch_id=latest_batch.batch_id if latest_batch else None,
        last_batch_status=latest_batch.status if latest_batch else None,
        last_batch_time=latest_batch.created_at if latest_batch else None,
        pending_transactions=pending,
        error_transactions=errors,
    )


@router.get("/customers", response_model=CustomerListResponse)
async def list_customers(
    current_merchant: Merchant = Depends(get_current_merchant),
    search: str | None = Query(None, description="Search by name/email/phone"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db_read)
):
    """
    List merchant's customers with balances
    """
    # Build query
    query = select(Customer, BalanceCache).outerjoin(
        BalanceCache, Customer.customer_id == BalanceCache.customer_id
    ).where(Customer.merchant_id == current_merchant.merchant_id)
    
    if search:
        search_pattern = f"%{search}%"
        query = query.where(
            (Customer.full_name.ilike(search_pattern)) |
            (Customer.email.ilike(search_pattern)) |
            (Customer.phone.ilike(search_pattern))
        )
    
    # Count total
    count_result = await db.execute(
        select(func.count()).select_from(Customer).where(
            Customer.merchant_id == current_merchant.merchant_id
        )
    )
    total = count_result.scalar()
    
    # Get paginated results
    offset = (page - 1) * page_size
    result = await db.execute(
        query.order_by(desc(Customer.created_at))
        .limit(page_size)
        .offset(offset)
    )
    customers = result.all()
    
    items = [
        CustomerListItem(
            customer_id=customer.customer_id,
            external_customer_id=customer.external_customer_id,
            full_name=customer.full_name,
            email=customer.email,
            phone=customer.phone,
            available_points=balance.available_points if balance else 0,
            total_earned=balance.total_earned if balance else 0,
            created_at=customer.created_at,
        )
        for customer, balance in customers
    ]
    
    return CustomerListResponse(
        total=total,
        page=page,
        page_size=page_size,
        items=items,
    )


@router.get("/reports/daily", response_model=list[DailySummaryResponse])
async def get_daily_report(
    current_merchant: Merchant = Depends(get_current_merchant),
    start_date: datetime = Query(..., description="Start date"),
    end_date: datetime = Query(..., description="End date"),
    db: AsyncSession = Depends(get_db_read)
):
    """
    Get daily summary reports
    """
    result = await db.execute(
        select(DailySummary).where(
            and_(
                DailySummary.merchant_id == current_merchant.merchant_id,
                DailySummary.summary_date >= start_date,
                DailySummary.summary_date <= end_date
            )
        ).order_by(DailySummary.summary_date)
    )
    summaries = result.scalars().all()
    
    return [
        DailySummaryResponse(
            summary_date=summary.summary_date,
            total_earned=summary.total_earned,
            total_burned=summary.total_burned,
            total_expired=summary.total_expired,
            active_customers=summary.active_customers,
            new_customers=summary.new_customers,
        )
        for summary in summaries
    ]
