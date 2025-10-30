"""
Rewards Configuration Router
Manage reward categories and items
"""
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, desc
from pydantic import BaseModel
from typing import Optional
from datetime import datetime

from app.database import get_db_read, get_db_write
from app.models import RewardCategory, RewardItem
from admin_portal.auth import get_current_admin_user, AdminUser

router = APIRouter(prefix="/admin/rewards", tags=["Admin - Rewards"])


class CategoryCreate(BaseModel):
    merchant_id: int
    name: str
    description: Optional[str] = None
    icon_url: Optional[str] = None
    display_order: int = 0


class CategoryUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    icon_url: Optional[str] = None
    display_order: Optional[int] = None
    is_active: Optional[bool] = None


class RewardItemCreate(BaseModel):
    merchant_id: int
    category_id: Optional[int] = None
    name: str
    description: Optional[str] = None
    image_url: Optional[str] = None
    images: Optional[list[str]] = None
    points_required: int
    stock_quantity: Optional[int] = None
    valid_from: Optional[datetime] = None
    valid_until: Optional[datetime] = None
    terms_conditions: Optional[str] = None
    is_featured: bool = False


class RewardItemUpdate(BaseModel):
    category_id: Optional[int] = None
    name: Optional[str] = None
    description: Optional[str] = None
    image_url: Optional[str] = None
    images: Optional[list[str]] = None
    points_required: Optional[int] = None
    stock_quantity: Optional[int] = None
    valid_from: Optional[datetime] = None
    valid_until: Optional[datetime] = None
    terms_conditions: Optional[str] = None
    is_featured: Optional[bool] = None
    is_active: Optional[bool] = None


# === CATEGORIES ===

@router.post("/categories", status_code=status.HTTP_201_CREATED)
async def create_category(
    payload: CategoryCreate,
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_write)
):
    """Create reward category"""
    category = RewardCategory(**payload.model_dump())
    db.add(category)
    await db.commit()
    await db.refresh(category)
    return category


@router.get("/categories")
async def list_categories(
    merchant_id: Optional[int] = None,
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_read)
):
    """List reward categories"""
    query = select(RewardCategory)
    if merchant_id:
        query = query.where(RewardCategory.merchant_id == merchant_id)
    
    result = await db.execute(query.order_by(RewardCategory.display_order))
    return result.scalars().all()


@router.put("/categories/{category_id}")
async def update_category(
    category_id: int,
    payload: CategoryUpdate,
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_write)
):
    """Update reward category"""
    result = await db.execute(
        select(RewardCategory).where(RewardCategory.category_id == category_id)
    )
    category = result.scalar_one_or_none()
    
    if not category:
        raise HTTPException(status_code=404, detail="Category not found")
    
    update_data = payload.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(category, field, value)
    
    await db.commit()
    await db.refresh(category)
    return category


@router.delete("/categories/{category_id}", status_code=204)
async def delete_category(
    category_id: int,
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_write)
):
    """Delete reward category"""
    result = await db.execute(
        select(RewardCategory).where(RewardCategory.category_id == category_id)
    )
    category = result.scalar_one_or_none()
    
    if not category:
        raise HTTPException(status_code=404, detail="Category not found")
    
    await db.delete(category)
    await db.commit()


# === ITEMS ===

@router.post("/items", status_code=status.HTTP_201_CREATED)
async def create_reward_item(
    payload: RewardItemCreate,
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_write)
):
    """Create reward item"""
    item = RewardItem(**payload.model_dump())
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return item


@router.get("/items")
async def list_reward_items(
    merchant_id: Optional[int] = None,
    category_id: Optional[int] = None,
    is_active: Optional[bool] = None,
    is_featured: Optional[bool] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_read)
):
    """List reward items with filters"""
    query = select(RewardItem)
    
    filters = []
    if merchant_id:
        filters.append(RewardItem.merchant_id == merchant_id)
    if category_id:
        filters.append(RewardItem.category_id == category_id)
    if is_active is not None:
        filters.append(RewardItem.is_active == is_active)
    if is_featured is not None:
        filters.append(RewardItem.is_featured == is_featured)
    
    if filters:
        from sqlalchemy import and_
        query = query.where(and_(*filters))
    
    # Count
    count_query = select(func.count()).select_from(RewardItem)
    if filters:
        count_query = count_query.where(and_(*filters))
    count_result = await db.execute(count_query)
    total = count_result.scalar()
    
    # Paginate
    offset = (page - 1) * page_size
    result = await db.execute(
        query.order_by(desc(RewardItem.created_at))
        .limit(page_size)
        .offset(offset)
    )
    items = result.scalars().all()
    
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": items
    }


@router.get("/items/{reward_id}")
async def get_reward_item(
    reward_id: int,
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_read)
):
    """Get reward item detail"""
    result = await db.execute(
        select(RewardItem).where(RewardItem.reward_id == reward_id)
    )
    item = result.scalar_one_or_none()
    
    if not item:
        raise HTTPException(status_code=404, detail="Reward item not found")
    
    return item


@router.put("/items/{reward_id}")
async def update_reward_item(
    reward_id: int,
    payload: RewardItemUpdate,
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_write)
):
    """Update reward item"""
    result = await db.execute(
        select(RewardItem).where(RewardItem.reward_id == reward_id)
    )
    item = result.scalar_one_or_none()
    
    if not item:
        raise HTTPException(status_code=404, detail="Reward item not found")
    
    update_data = payload.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(item, field, value)
    
    item.updated_at = datetime.utcnow()
    await db.commit()
    await db.refresh(item)
    return item


@router.post("/items/{reward_id}/adjust-stock")
async def adjust_stock(
    reward_id: int,
    quantity: int = Query(..., description="Stock quantity to add (positive) or remove (negative)"),
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_write)
):
    """Adjust reward item stock"""
    result = await db.execute(
        select(RewardItem).where(RewardItem.reward_id == reward_id)
    )
    item = result.scalar_one_or_none()
    
    if not item:
        raise HTTPException(status_code=404, detail="Reward item not found")
    
    if item.stock_quantity is None:
        item.stock_quantity = 0
    
    new_stock = item.stock_quantity + quantity
    if new_stock < 0:
        raise HTTPException(status_code=400, detail="Stock cannot be negative")
    
    item.stock_quantity = new_stock
    await db.commit()
    
    return {
        "reward_id": reward_id,
        "old_stock": item.stock_quantity - quantity,
        "adjustment": quantity,
        "new_stock": new_stock
    }
