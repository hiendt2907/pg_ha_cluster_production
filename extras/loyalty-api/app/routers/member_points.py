"""
Member Points Router
GET /api/v1/member/points/balance - Get point balance
GET /api/v1/member/points/history - Get transaction history
GET /api/v1/member/points/expiring - Get points expiring soon
"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, or_, func, desc
from datetime import datetime, timedelta

from app.database import get_db_read
from app.models import Customer, BalanceCache, PointTransactionTemp, PointLedger
from app.schemas.points import (
    PointBalanceResponse,
    TransactionHistoryResponse,
    TransactionResponse,
    ExpiringPointsResponse,
)
from app.dependencies import get_current_member


router = APIRouter(prefix="/api/v1/member/points", tags=["Member Points"])


@router.get("/balance", response_model=PointBalanceResponse)
async def get_point_balance(
    current_member: Customer = Depends(get_current_member),
    db: AsyncSession = Depends(get_db_read)
):
    """
    Get member's current point balance
    
    Returns:
    - available_points: Points available to use
    - pending_points: Points being reconciled
    - total_earned: Lifetime earned points
    - total_burned: Lifetime burned points
    """
    result = await db.execute(
        select(BalanceCache).where(BalanceCache.customer_id == current_member.customer_id)
    )
    balance = result.scalar_one_or_none()
    
    if not balance:
        # No transactions yet, return zero balance
        return PointBalanceResponse(
            customer_id=current_member.customer_id,
            merchant_id=current_member.merchant_id,
            external_customer_id=current_member.external_customer_id,
            available_points=0,
            pending_points=0,
            total_earned=0,
            total_burned=0,
            last_tx_at=None,
        )
    
    return PointBalanceResponse(
        customer_id=balance.customer_id,
        merchant_id=balance.merchant_id,
        external_customer_id=balance.external_customer_id,
        available_points=balance.available_points,
        pending_points=balance.pending_points,
        total_earned=balance.total_earned,
        total_burned=balance.total_burned,
        last_tx_at=balance.last_tx_at,
    )


@router.get("/history", response_model=TransactionHistoryResponse)
async def get_transaction_history(
    current_member: Customer = Depends(get_current_member),
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(20, ge=1, le=100, description="Items per page"),
    db: AsyncSession = Depends(get_db_read)
):
    """
    Get member's transaction history (HOT + COLD)
    
    Returns paginated list of transactions from both:
    - Hot table (recent pending/reconciled transactions)
    - Cold ledger (historical reconciled transactions)
    """
    offset = (page - 1) * page_size
    
    # Query HOT table (recent transactions)
    hot_query = select(PointTransactionTemp).where(
        PointTransactionTemp.customer_id == current_member.customer_id
    ).order_by(desc(PointTransactionTemp.created_at)).limit(page_size).offset(offset)
    
    hot_result = await db.execute(hot_query)
    hot_transactions = hot_result.scalars().all()
    
    # If we need more records, query COLD ledger
    items = []
    for tx in hot_transactions:
        items.append(TransactionResponse(
            tx_temp_id=tx.tx_temp_id,
            customer_id=tx.customer_id,
            merchant_id=tx.merchant_id,
            external_customer_id=tx.external_customer_id,
            transaction_type=tx.transaction_type.value,
            points=tx.points,
            order_id=tx.order_id,
            order_amount=float(tx.order_amount) if tx.order_amount else None,
            description=tx.description,
            status=tx.status.value,
            created_at=tx.created_at,
            expires_at=tx.expires_at,
        ))
    
    # Get total count
    count_query = select(func.count()).select_from(PointTransactionTemp).where(
        PointTransactionTemp.customer_id == current_member.customer_id
    )
    total_result = await db.execute(count_query)
    total = total_result.scalar()
    
    return TransactionHistoryResponse(
        total=total,
        page=page,
        page_size=page_size,
        items=items,
    )


@router.get("/expiring", response_model=ExpiringPointsResponse)
async def get_expiring_points(
    current_member: Customer = Depends(get_current_member),
    db: AsyncSession = Depends(get_db_read)
):
    """
    Get points expiring in next 30 days and 7 days
    """
    now = datetime.utcnow()
    days_30 = now + timedelta(days=30)
    days_7 = now + timedelta(days=7)
    
    # Points expiring in 30 days
    result_30 = await db.execute(
        select(func.sum(PointLedger.points)).where(
            and_(
                PointLedger.customer_id == current_member.customer_id,
                PointLedger.transaction_type == "earn",
                PointLedger.expires_at.isnot(None),
                PointLedger.expires_at > now,
                PointLedger.expires_at <= days_30
            )
        )
    )
    points_30 = result_30.scalar() or 0
    
    # Points expiring in 7 days
    result_7 = await db.execute(
        select(func.sum(PointLedger.points)).where(
            and_(
                PointLedger.customer_id == current_member.customer_id,
                PointLedger.transaction_type == "earn",
                PointLedger.expires_at.isnot(None),
                PointLedger.expires_at > now,
                PointLedger.expires_at <= days_7
            )
        )
    )
    points_7 = result_7.scalar() or 0
    
    # Earliest expiry date
    result_earliest = await db.execute(
        select(func.min(PointLedger.expires_at)).where(
            and_(
                PointLedger.customer_id == current_member.customer_id,
                PointLedger.transaction_type == "earn",
                PointLedger.expires_at.isnot(None),
                PointLedger.expires_at > now
            )
        )
    )
    earliest_expiry = result_earliest.scalar()
    
    return ExpiringPointsResponse(
        customer_id=current_member.customer_id,
        points_expiring_30days=int(points_30),
        points_expiring_7days=int(points_7),
        earliest_expiry_date=earliest_expiry,
    )
