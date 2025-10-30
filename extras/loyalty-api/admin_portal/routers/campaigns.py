"""
Campaign Management Router
Manage gamification campaigns: lucky draws and challenges
"""
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, desc
from pydantic import BaseModel
from typing import Optional
from datetime import datetime

from app.database import get_db_read, get_db_write
from app.models import LuckyDraw, Challenge
from admin_portal.auth import get_current_admin_user, AdminUser

router = APIRouter(prefix="/admin/campaigns", tags=["Admin - Campaigns"])


# === LUCKY DRAWS ===

class LuckyDrawCreate(BaseModel):
    merchant_id: int
    name: str
    description: Optional[str] = None
    image_url: Optional[str] = None
    entry_cost_points: int
    prizes: list[dict]  # [{"type": "points", "value": 100, "probability": 0.5}, ...]
    max_draws_per_day: Optional[int] = None
    max_draws_per_user: Optional[int] = None
    valid_from: datetime
    valid_until: datetime


class LuckyDrawUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    image_url: Optional[str] = None
    entry_cost_points: Optional[int] = None
    prizes: Optional[list[dict]] = None
    max_draws_per_day: Optional[int] = None
    max_draws_per_user: Optional[int] = None
    valid_from: Optional[datetime] = None
    valid_until: Optional[datetime] = None
    is_active: Optional[bool] = None


@router.post("/lucky-draws", status_code=status.HTTP_201_CREATED)
async def create_lucky_draw(
    payload: LuckyDrawCreate,
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_write)
):
    """
    Create lucky draw campaign
    """
    # Validate probabilities sum to ~1.0
    total_prob = sum(prize.get("probability", 0) for prize in payload.prizes)
    if not (0.99 <= total_prob <= 1.01):
        raise HTTPException(
            status_code=400,
            detail=f"Prize probabilities must sum to 1.0 (got {total_prob})"
        )
    
    draw = LuckyDraw(**payload.model_dump())
    db.add(draw)
    await db.commit()
    await db.refresh(draw)
    return draw


@router.get("/lucky-draws")
async def list_lucky_draws(
    merchant_id: Optional[int] = None,
    is_active: Optional[bool] = None,
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_read)
):
    """List lucky draw campaigns"""
    query = select(LuckyDraw)
    
    filters = []
    if merchant_id:
        filters.append(LuckyDraw.merchant_id == merchant_id)
    if is_active is not None:
        filters.append(LuckyDraw.is_active == is_active)
    
    if filters:
        from sqlalchemy import and_
        query = query.where(and_(*filters))
    
    result = await db.execute(query.order_by(desc(LuckyDraw.created_at)))
    return result.scalars().all()


@router.get("/lucky-draws/{draw_id}")
async def get_lucky_draw(
    draw_id: int,
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_read)
):
    """Get lucky draw details with statistics"""
    result = await db.execute(
        select(LuckyDraw).where(LuckyDraw.draw_id == draw_id)
    )
    draw = result.scalar_one_or_none()
    
    if not draw:
        raise HTTPException(status_code=404, detail="Lucky draw not found")
    
    # Get stats
    from app.models import DrawHistory
    stats_result = await db.execute(
        select(
            func.count().label("total_spins"),
            func.sum(DrawHistory.points_spent).label("total_points_spent"),
            func.count(func.distinct(DrawHistory.customer_id)).label("unique_players")
        ).where(DrawHistory.draw_id == draw_id)
    )
    stats = stats_result.first()
    
    return {
        **draw.__dict__,
        "stats": {
            "total_spins": stats.total_spins or 0,
            "total_points_spent": int(stats.total_points_spent or 0),
            "unique_players": stats.unique_players or 0
        }
    }


@router.put("/lucky-draws/{draw_id}")
async def update_lucky_draw(
    draw_id: int,
    payload: LuckyDrawUpdate,
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_write)
):
    """Update lucky draw campaign"""
    result = await db.execute(
        select(LuckyDraw).where(LuckyDraw.draw_id == draw_id)
    )
    draw = result.scalar_one_or_none()
    
    if not draw:
        raise HTTPException(status_code=404, detail="Lucky draw not found")
    
    update_data = payload.model_dump(exclude_unset=True)
    
    # Validate probabilities if prizes are updated
    if "prizes" in update_data:
        total_prob = sum(prize.get("probability", 0) for prize in update_data["prizes"])
        if not (0.99 <= total_prob <= 1.01):
            raise HTTPException(
                status_code=400,
                detail=f"Prize probabilities must sum to 1.0 (got {total_prob})"
            )
    
    for field, value in update_data.items():
        setattr(draw, field, value)
    
    await db.commit()
    await db.refresh(draw)
    return draw


# === CHALLENGES ===

class ChallengeCreate(BaseModel):
    merchant_id: int
    name: str
    description: Optional[str] = None
    image_url: Optional[str] = None
    challenge_type: str  # "purchase_count", "points_earned", etc.
    target_value: int
    reward_points: int
    valid_from: datetime
    valid_until: datetime


class ChallengeUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    image_url: Optional[str] = None
    challenge_type: Optional[str] = None
    target_value: Optional[int] = None
    reward_points: Optional[int] = None
    valid_from: Optional[datetime] = None
    valid_until: Optional[datetime] = None
    is_active: Optional[bool] = None


@router.post("/challenges", status_code=status.HTTP_201_CREATED)
async def create_challenge(
    payload: ChallengeCreate,
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_write)
):
    """Create challenge campaign"""
    challenge = Challenge(**payload.model_dump())
    db.add(challenge)
    await db.commit()
    await db.refresh(challenge)
    return challenge


@router.get("/challenges")
async def list_challenges(
    merchant_id: Optional[int] = None,
    is_active: Optional[bool] = None,
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_read)
):
    """List challenge campaigns"""
    query = select(Challenge)
    
    filters = []
    if merchant_id:
        filters.append(Challenge.merchant_id == merchant_id)
    if is_active is not None:
        filters.append(Challenge.is_active == is_active)
    
    if filters:
        from sqlalchemy import and_
        query = query.where(and_(*filters))
    
    result = await db.execute(query.order_by(desc(Challenge.created_at)))
    return result.scalars().all()


@router.get("/challenges/{challenge_id}")
async def get_challenge(
    challenge_id: int,
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_read)
):
    """Get challenge details with statistics"""
    result = await db.execute(
        select(Challenge).where(Challenge.challenge_id == challenge_id)
    )
    challenge = result.scalar_one_or_none()
    
    if not challenge:
        raise HTTPException(status_code=404, detail="Challenge not found")
    
    # Get stats
    from app.models import ChallengeProgress
    stats_result = await db.execute(
        select(
            func.count().label("total_participants"),
            func.count().filter(ChallengeProgress.is_completed == True).label("completed"),
            func.count().filter(ChallengeProgress.is_claimed == True).label("claimed")
        ).where(ChallengeProgress.challenge_id == challenge_id)
    )
    stats = stats_result.first()
    
    return {
        **challenge.__dict__,
        "stats": {
            "total_participants": stats.total_participants or 0,
            "completed": stats.completed or 0,
            "claimed": stats.claimed or 0,
            "completion_rate": round((stats.completed or 0) / max(stats.total_participants or 1, 1) * 100, 2)
        }
    }


@router.put("/challenges/{challenge_id}")
async def update_challenge(
    challenge_id: int,
    payload: ChallengeUpdate,
    admin: AdminUser = Depends(get_current_admin_user),
    db: AsyncSession = Depends(get_db_write)
):
    """Update challenge campaign"""
    result = await db.execute(
        select(Challenge).where(Challenge.challenge_id == challenge_id)
    )
    challenge = result.scalar_one_or_none()
    
    if not challenge:
        raise HTTPException(status_code=404, detail="Challenge not found")
    
    update_data = payload.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(challenge, field, value)
    
    await db.commit()
    await db.refresh(challenge)
    return challenge
