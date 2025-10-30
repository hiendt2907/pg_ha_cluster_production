"""
Member Rewards Router
GET /api/v1/member/rewards/catalog - Browse reward catalog
GET /api/v1/member/rewards/{reward_id} - Get reward detail
POST /api/v1/member/rewards/{reward_id}/redeem - Redeem reward
GET /api/v1/member/rewards/redemptions - My redemption history
"""
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, or_, func, desc
from datetime import datetime

from app.database import get_db_read, get_db_write
from app.models import (
    Customer, RewardCategory, RewardItem, RewardRedemption, 
    BalanceCache
)
from app.schemas.rewards import (
    RewardListResponse,
    RewardCategoryResponse,
    RewardItemResponse,
    RewardRedemptionRequest,
    RewardRedemptionResponse,
    RewardRedemptionListResponse,
)
from app.dependencies import get_current_member


router = APIRouter(prefix="/api/v1/member/rewards", tags=["Member Rewards"])


@router.get("/catalog", response_model=RewardListResponse)
async def get_reward_catalog(
    current_member: Customer = Depends(get_current_member),
    category_id: int | None = Query(None, description="Filter by category"),
    is_featured: bool | None = Query(None, description="Show only featured"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db_read)
):
    """
    Browse reward catalog with filters
    """
    # Get categories
    cat_result = await db.execute(
        select(RewardCategory).where(
            and_(
                RewardCategory.merchant_id == current_member.merchant_id,
                RewardCategory.is_active == True
            )
        ).order_by(RewardCategory.display_order)
    )
    categories = cat_result.scalars().all()
    
    # Build items query
    items_query = select(RewardItem).where(
        and_(
            RewardItem.merchant_id == current_member.merchant_id,
            RewardItem.is_active == True
        )
    )
    
    if category_id:
        items_query = items_query.where(RewardItem.category_id == category_id)
    
    if is_featured is not None:
        items_query = items_query.where(RewardItem.is_featured == is_featured)
    
    # Count total
    count_query = select(func.count()).select_from(RewardItem).where(
        items_query.whereclause
    )
    total_result = await db.execute(count_query)
    total = total_result.scalar()
    
    # Get paginated items
    offset = (page - 1) * page_size
    items_query = items_query.order_by(
        desc(RewardItem.is_featured),
        RewardItem.display_order,
        desc(RewardItem.created_at)
    ).limit(page_size).offset(offset)
    
    items_result = await db.execute(items_query)
    items = items_result.scalars().all()
    
    # Format response
    category_list = [
        RewardCategoryResponse(
            category_id=cat.category_id,
            name=cat.name,
            description=cat.description,
            icon_url=cat.icon_url,
            display_order=cat.display_order,
            is_active=cat.is_active,
        )
        for cat in categories
    ]
    
    item_list = [
        RewardItemResponse(
            reward_id=item.reward_id,
            merchant_id=item.merchant_id,
            category_id=item.category_id,
            name=item.name,
            description=item.description,
            image_url=item.image_url,
            images=item.images if isinstance(item.images, list) else [],
            points_required=item.points_required,
            stock_quantity=item.stock_quantity,
            stock_available=(item.stock_quantity - item.stock_reserved) if item.stock_quantity else None,
            valid_from=item.valid_from,
            valid_until=item.valid_until,
            terms_conditions=item.terms_conditions,
            is_featured=item.is_featured,
            is_active=item.is_active,
        )
        for item in items
    ]
    
    return RewardListResponse(
        total=total,
        page=page,
        page_size=page_size,
        categories=category_list,
        items=item_list,
    )


@router.get("/{reward_id}", response_model=RewardItemResponse)
async def get_reward_detail(
    reward_id: int,
    current_member: Customer = Depends(get_current_member),
    db: AsyncSession = Depends(get_db_read)
):
    """
    Get detailed reward information
    """
    result = await db.execute(
        select(RewardItem).where(
            and_(
                RewardItem.reward_id == reward_id,
                RewardItem.merchant_id == current_member.merchant_id
            )
        )
    )
    reward = result.scalar_one_or_none()
    
    if not reward:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Reward not found"
        )
    
    return RewardItemResponse(
        reward_id=reward.reward_id,
        merchant_id=reward.merchant_id,
        category_id=reward.category_id,
        name=reward.name,
        description=reward.description,
        image_url=reward.image_url,
        images=reward.images if isinstance(reward.images, list) else [],
        points_required=reward.points_required,
        stock_quantity=reward.stock_quantity,
        stock_available=(reward.stock_quantity - reward.stock_reserved) if reward.stock_quantity else None,
        valid_from=reward.valid_from,
        valid_until=reward.valid_until,
        terms_conditions=reward.terms_conditions,
        is_featured=reward.is_featured,
        is_active=reward.is_active,
    )


@router.post("/{reward_id}/redeem", response_model=RewardRedemptionResponse, status_code=status.HTTP_201_CREATED)
async def redeem_reward(
    reward_id: int,
    payload: RewardRedemptionRequest,
    current_member: Customer = Depends(get_current_member),
    db: AsyncSession = Depends(get_db_write)
):
    """
    Redeem reward with points
    
    Validates:
    - Reward exists and active
    - Sufficient points
    - Stock availability
    - Validity period
    """
    # 1. Get reward
    result = await db.execute(
        select(RewardItem).where(
            and_(
                RewardItem.reward_id == reward_id,
                RewardItem.merchant_id == current_member.merchant_id
            )
        )
    )
    reward = result.scalar_one_or_none()
    
    if not reward:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Reward not found"
        )
    
    if not reward.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Reward is not active"
        )
    
    # 2. Check validity period
    now = datetime.utcnow()
    if reward.valid_from and now < reward.valid_from:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Reward not yet available"
        )
    
    if reward.valid_until and now > reward.valid_until:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Reward has expired"
        )
    
    # 3. Check stock
    if reward.stock_quantity is not None:
        available = reward.stock_quantity - reward.stock_reserved
        if available <= 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Reward is out of stock"
            )
    
    # 4. Check member's points
    balance_result = await db.execute(
        select(BalanceCache).where(BalanceCache.customer_id == current_member.customer_id)
    )
    balance = balance_result.scalar_one_or_none()
    
    if not balance or balance.available_points < reward.points_required:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Insufficient points. Required: {reward.points_required}, Available: {balance.available_points if balance else 0}"
        )
    
    # 5. Reserve stock
    if reward.stock_quantity is not None:
        reward.stock_reserved += 1
    
    # 6. Deduct points (will trigger point burn transaction)
    balance.available_points -= reward.points_required
    balance.total_burned += reward.points_required
    
    # 7. Create redemption record
    redemption = RewardRedemption(
        customer_id=current_member.customer_id,
        reward_id=reward.reward_id,
        merchant_id=current_member.merchant_id,
        points_spent=reward.points_required,
        status="pending",
        delivery_address=payload.delivery_address,
        delivery_phone=payload.delivery_phone,
        notes=payload.notes,
    )
    
    db.add(redemption)
    await db.commit()
    await db.refresh(redemption)
    
    return RewardRedemptionResponse(
        redemption_id=redemption.redemption_id,
        customer_id=redemption.customer_id,
        reward_id=redemption.reward_id,
        reward_name=reward.name,
        points_spent=redemption.points_spent,
        status=redemption.status.value,
        delivery_address=redemption.delivery_address,
        tracking_code=redemption.tracking_code,
        redeemed_at=redemption.redeemed_at,
        approved_at=redemption.approved_at,
        shipped_at=redemption.shipped_at,
        completed_at=redemption.completed_at,
    )


@router.get("/redemptions", response_model=RewardRedemptionListResponse)
async def get_my_redemptions(
    current_member: Customer = Depends(get_current_member),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db_read)
):
    """
    Get member's reward redemption history
    """
    # Count total
    count_result = await db.execute(
        select(func.count()).select_from(RewardRedemption).where(
            RewardRedemption.customer_id == current_member.customer_id
        )
    )
    total = count_result.scalar()
    
    # Get paginated redemptions
    offset = (page - 1) * page_size
    result = await db.execute(
        select(RewardRedemption, RewardItem.name)
        .join(RewardItem, RewardRedemption.reward_id == RewardItem.reward_id)
        .where(RewardRedemption.customer_id == current_member.customer_id)
        .order_by(desc(RewardRedemption.redeemed_at))
        .limit(page_size)
        .offset(offset)
    )
    redemptions = result.all()
    
    items = [
        RewardRedemptionResponse(
            redemption_id=redemption.redemption_id,
            customer_id=redemption.customer_id,
            reward_id=redemption.reward_id,
            reward_name=reward_name,
            points_spent=redemption.points_spent,
            status=redemption.status.value,
            delivery_address=redemption.delivery_address,
            tracking_code=redemption.tracking_code,
            redeemed_at=redemption.redeemed_at,
            approved_at=redemption.approved_at,
            shipped_at=redemption.shipped_at,
            completed_at=redemption.completed_at,
        )
        for redemption, reward_name in redemptions
    ]
    
    return RewardRedemptionListResponse(
        total=total,
        page=page,
        page_size=page_size,
        items=items,
    )
