"""
Customer Management Router
Search, view, and manage customer data
"""
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, desc, and_
from pydantic import BaseModel
from typing import Optional
from datetime import datetime

from app.database import get_db_read, get_db_write
from app.models import Customer, BalanceCache, PointTransactionTemp, CustomerTier, MembershipTier
from admin_portal.auth import get_current_admin_user, AdminUser

router = APIRouter(prefix="/admin/customers", tags=["Admin - Customers"])


class CustomerDetailResponse(BaseModel):
    customer_id: int
    merchant_id: int
    external_customer_id: str
    full_name: Optional[str]
    email: Optional[str]
    phone: Optional[str]
    date_of_birth: Optional[str]
    gender: Optional[str]
    avatar_url: Optional[str]
    status: str
    created_at: str
    last_login: Optional[str]
    
    # Balance info
    available_points: int
    pending_points: int
    total_earned: int
    total_burned: int
    
    # Tier info
    current_tier_name: Optional[str]
    next_tier_name: Optional[str]
    
    class Config:
        from_attributes = True


class CustomerListItem(BaseModel):
    customer_id: int
    external_customer_id: str
    full_name: Optional[str]
    email: Optional[str]
    phone: Optional[str]
    available_points: int
    total_earned: int
    current_tier_name: Optional[str]
    status: str
    created_at: str


class CustomerListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[CustomerListItem]


class TransactionItem(BaseModel):
    tx_temp_id: int
    transaction_type: str
    points: int
    order_id: Optional[str]
    description: Optional[str]
    status: str
    created_at: str


class TransactionHistoryResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[TransactionItem]


@router.get("/", response_model=CustomerListResponse)
async def search_customers(
    merchant_id: Optional[int] = None,
    search: Optional[str] = None,
    status_filter: Optional[str] = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_read)
):
    """
    Search customers with filters
    """
    # Build query with joins
    query = select(Customer, BalanceCache, CustomerTier, MembershipTier).outerjoin(
        BalanceCache, Customer.customer_id == BalanceCache.customer_id
    ).outerjoin(
        CustomerTier, Customer.customer_id == CustomerTier.customer_id
    ).outerjoin(
        MembershipTier, CustomerTier.current_tier_id == MembershipTier.tier_id
    )
    
    # Filters
    filters = []
    if merchant_id:
        filters.append(Customer.merchant_id == merchant_id)
    
    if search:
        search_pattern = f"%{search}%"
        filters.append(
            (Customer.full_name.ilike(search_pattern)) |
            (Customer.email.ilike(search_pattern)) |
            (Customer.phone.ilike(search_pattern)) |
            (Customer.external_customer_id.ilike(search_pattern))
        )
    
    if status_filter:
        filters.append(Customer.status == status_filter)
    
    if filters:
        query = query.where(and_(*filters))
    
    # Count total
    count_result = await db.execute(
        select(func.count()).select_from(Customer).where(and_(*filters)) if filters
        else select(func.count()).select_from(Customer)
    )
    total = count_result.scalar()
    
    # Get paginated results
    offset = (page - 1) * page_size
    result = await db.execute(
        query.order_by(desc(Customer.created_at))
        .limit(page_size)
        .offset(offset)
    )
    rows = result.all()
    
    items = [
        CustomerListItem(
            customer_id=customer.customer_id,
            external_customer_id=customer.external_customer_id,
            full_name=customer.full_name,
            email=customer.email,
            phone=customer.phone,
            available_points=balance.available_points if balance else 0,
            total_earned=balance.total_earned if balance else 0,
            current_tier_name=tier.name if tier else None,
            status=customer.status,
            created_at=customer.created_at.isoformat(),
        )
        for customer, balance, customer_tier, tier in rows
    ]
    
    return CustomerListResponse(
        total=total,
        page=page,
        page_size=page_size,
        items=items
    )


@router.get("/{customer_id}", response_model=CustomerDetailResponse)
async def get_customer_detail(
    customer_id: int,
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_read)
):
    """
    Get detailed customer information
    """
    # Get customer with balance and tier
    result = await db.execute(
        select(Customer, BalanceCache, CustomerTier, MembershipTier).outerjoin(
            BalanceCache, Customer.customer_id == BalanceCache.customer_id
        ).outerjoin(
            CustomerTier, Customer.customer_id == CustomerTier.customer_id
        ).outerjoin(
            MembershipTier, CustomerTier.current_tier_id == MembershipTier.tier_id
        ).where(Customer.customer_id == customer_id)
    )
    row = result.first()
    
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Customer not found"
        )
    
    customer, balance, customer_tier, current_tier = row
    
    # Get next tier if exists
    next_tier = None
    if customer_tier and customer_tier.next_tier_id:
        next_tier_result = await db.execute(
            select(MembershipTier).where(MembershipTier.tier_id == customer_tier.next_tier_id)
        )
        next_tier = next_tier_result.scalar_one_or_none()
    
    return CustomerDetailResponse(
        customer_id=customer.customer_id,
        merchant_id=customer.merchant_id,
        external_customer_id=customer.external_customer_id,
        full_name=customer.full_name,
        email=customer.email,
        phone=customer.phone,
        date_of_birth=customer.date_of_birth.isoformat() if customer.date_of_birth else None,
        gender=customer.gender,
        avatar_url=customer.avatar_url,
        status=customer.status,
        created_at=customer.created_at.isoformat(),
        last_login=customer.last_login.isoformat() if customer.last_login else None,
        available_points=balance.available_points if balance else 0,
        pending_points=balance.pending_points if balance else 0,
        total_earned=balance.total_earned if balance else 0,
        total_burned=balance.total_burned if balance else 0,
        current_tier_name=current_tier.name if current_tier else None,
        next_tier_name=next_tier.name if next_tier else None,
    )


@router.get("/{customer_id}/transactions", response_model=TransactionHistoryResponse)
async def get_customer_transactions(
    customer_id: int,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_read)
):
    """
    Get customer transaction history
    """
    # Verify customer exists
    customer_result = await db.execute(
        select(Customer).where(Customer.customer_id == customer_id)
    )
    if not customer_result.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Customer not found"
        )
    
    # Count total transactions
    count_result = await db.execute(
        select(func.count()).select_from(PointTransactionTemp).where(
            PointTransactionTemp.customer_id == customer_id
        )
    )
    total = count_result.scalar()
    
    # Get paginated transactions
    offset = (page - 1) * page_size
    result = await db.execute(
        select(PointTransactionTemp).where(
            PointTransactionTemp.customer_id == customer_id
        ).order_by(desc(PointTransactionTemp.created_at))
        .limit(page_size)
        .offset(offset)
    )
    transactions = result.scalars().all()
    
    items = [
        TransactionItem(
            tx_temp_id=tx.tx_temp_id,
            transaction_type=tx.transaction_type.value,
            points=tx.points,
            order_id=tx.order_id,
            description=tx.description,
            status=tx.status.value,
            created_at=tx.created_at.isoformat(),
        )
        for tx in transactions
    ]
    
    return TransactionHistoryResponse(
        total=total,
        page=page,
        page_size=page_size,
        items=items
    )


@router.post("/{customer_id}/adjust-points")
async def adjust_customer_points(
    customer_id: int,
    points: int = Query(..., description="Points to add (positive) or deduct (negative)"),
    reason: str = Query(..., description="Reason for adjustment"),
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_write)
):
    """
    Manual point adjustment (admin override)
    """
    # Verify customer exists
    customer_result = await db.execute(
        select(Customer).where(Customer.customer_id == customer_id)
    )
    customer = customer_result.scalar_one_or_none()
    
    if not customer:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Customer not found"
        )
    
    # Create transaction
    from app.models import PointTransactionTemp
    transaction = PointTransactionTemp(
        customer_id=customer_id,
        merchant_id=customer.merchant_id,
        external_customer_id=customer.external_customer_id,
        transaction_type="earn" if points > 0 else "burn",
        points=abs(points),
        description=f"ADMIN ADJUSTMENT by {admin.username}: {reason}",
        status="completed",
        idempotency_key=f"admin_adjust_{customer_id}_{datetime.utcnow().timestamp()}",
    )
    
    db.add(transaction)
    await db.commit()
    
    return {
        "message": "Points adjusted successfully",
        "customer_id": customer_id,
        "points_adjusted": points,
        "reason": reason,
        "adjusted_by": admin.username
    }
