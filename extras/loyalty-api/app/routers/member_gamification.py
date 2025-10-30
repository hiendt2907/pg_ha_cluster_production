"""
Member Gamification Router
GET /api/v1/member/gamification/lucky-draws - Get active lucky draws
POST /api/v1/member/gamification/lucky-draws/{draw_id}/spin - Spin wheel
GET /api/v1/member/gamification/draw-history - Get draw history
GET /api/v1/member/gamification/challenges - Get active challenges
POST /api/v1/member/gamification/challenges/{challenge_id}/claim - Claim challenge reward
"""
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, func, desc
from datetime import datetime
import random

from app.database import get_db_read, get_db_write
from app.models import (
    Customer, LuckyDraw, DrawHistory, Challenge, 
    ChallengeProgress, BalanceCache
)
from app.schemas.gamification import (
    LuckyDrawResponse,
    SpinWheelRequest,
    DrawResultResponse,
    DrawHistoryResponse,
    ChallengeResponse,
    ChallengeListResponse,
    ChallengeClaimRequest,
)
from app.dependencies import get_current_member


router = APIRouter(prefix="/api/v1/member/gamification", tags=["Member Gamification"])


@router.get("/lucky-draws", response_model=list[LuckyDrawResponse])
async def get_lucky_draws(
    current_member: Customer = Depends(get_current_member),
    db: AsyncSession = Depends(get_db_read)
):
    """
    Get active lucky draw campaigns
    """
    now = datetime.utcnow()
    
    result = await db.execute(
        select(LuckyDraw).where(
            and_(
                LuckyDraw.merchant_id == current_member.merchant_id,
                LuckyDraw.is_active == True,
                LuckyDraw.valid_from <= now,
                LuckyDraw.valid_until >= now
            )
        ).order_by(desc(LuckyDraw.created_at))
    )
    draws = result.scalars().all()
    
    # Get user's draw counts
    draw_list = []
    for draw in draws:
        # Count today's draws
        today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        today_count_result = await db.execute(
            select(func.count()).select_from(DrawHistory).where(
                and_(
                    DrawHistory.customer_id == current_member.customer_id,
                    DrawHistory.draw_id == draw.draw_id,
                    DrawHistory.drawn_at >= today_start
                )
            )
        )
        user_draws_today = today_count_result.scalar()
        
        # Count total draws
        total_count_result = await db.execute(
            select(func.count()).select_from(DrawHistory).where(
                and_(
                    DrawHistory.customer_id == current_member.customer_id,
                    DrawHistory.draw_id == draw.draw_id
                )
            )
        )
        user_total_draws = total_count_result.scalar()
        
        # Check if can play
        can_play = True
        if draw.max_draws_per_day and user_draws_today >= draw.max_draws_per_day:
            can_play = False
        if draw.max_draws_per_user and user_total_draws >= draw.max_draws_per_user:
            can_play = False
        
        draw_list.append(
            LuckyDrawResponse(
                draw_id=draw.draw_id,
                merchant_id=draw.merchant_id,
                name=draw.name,
                description=draw.description,
                image_url=draw.image_url,
                entry_cost_points=draw.entry_cost_points,
                prizes=draw.prizes,
                max_draws_per_day=draw.max_draws_per_day,
                max_draws_per_user=draw.max_draws_per_user,
                valid_from=draw.valid_from,
                valid_until=draw.valid_until,
                is_active=draw.is_active,
                user_draws_today=user_draws_today,
                user_total_draws=user_total_draws,
                can_play=can_play,
            )
        )
    
    return draw_list


@router.post("/lucky-draws/{draw_id}/spin", response_model=DrawResultResponse, status_code=status.HTTP_201_CREATED)
async def spin_wheel(
    draw_id: int,
    current_member: Customer = Depends(get_current_member),
    db: AsyncSession = Depends(get_db_write)
):
    """
    Spin lucky draw wheel
    
    Validates:
    - Draw exists and active
    - Sufficient points
    - Daily/total limits not exceeded
    
    Returns random prize based on probability
    """
    # 1. Get draw
    result = await db.execute(
        select(LuckyDraw).where(
            and_(
                LuckyDraw.draw_id == draw_id,
                LuckyDraw.merchant_id == current_member.merchant_id
            )
        )
    )
    draw = result.scalar_one_or_none()
    
    if not draw:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lucky draw not found"
        )
    
    if not draw.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Lucky draw is not active"
        )
    
    # 2. Check validity
    now = datetime.utcnow()
    if now < draw.valid_from or now > draw.valid_until:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Lucky draw is not valid at this time"
        )
    
    # 3. Check daily limit
    if draw.max_draws_per_day:
        today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        today_count_result = await db.execute(
            select(func.count()).select_from(DrawHistory).where(
                and_(
                    DrawHistory.customer_id == current_member.customer_id,
                    DrawHistory.draw_id == draw.draw_id,
                    DrawHistory.drawn_at >= today_start
                )
            )
        )
        today_count = today_count_result.scalar()
        if today_count >= draw.max_draws_per_day:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Daily draw limit exceeded"
            )
    
    # 4. Check total limit
    if draw.max_draws_per_user:
        total_count_result = await db.execute(
            select(func.count()).select_from(DrawHistory).where(
                and_(
                    DrawHistory.customer_id == current_member.customer_id,
                    DrawHistory.draw_id == draw.draw_id
                )
            )
        )
        total_count = total_count_result.scalar()
        if total_count >= draw.max_draws_per_user:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Total draw limit exceeded"
            )
    
    # 5. Check points
    balance_result = await db.execute(
        select(BalanceCache).where(BalanceCache.customer_id == current_member.customer_id)
    )
    balance = balance_result.scalar_one_or_none()
    
    if not balance or balance.available_points < draw.entry_cost_points:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Insufficient points"
        )
    
    # 6. Deduct points
    balance.available_points -= draw.entry_cost_points
    balance.total_burned += draw.entry_cost_points
    
    # 7. Calculate prize (simple random based on weights)
    # Prize format: [{"type": "points", "value": 100, "probability": 0.5}, ...]
    prizes = draw.prizes if isinstance(draw.prizes, list) else []
    total_weight = sum(p.get("probability", 0) for p in prizes)
    
    rand_val = random.random() * total_weight
    cumulative = 0
    selected_prize = None
    
    for prize in prizes:
        cumulative += prize.get("probability", 0)
        if rand_val <= cumulative:
            selected_prize = prize
            break
    
    if not selected_prize:
        selected_prize = {"type": "nothing", "value": None}
    
    # 8. Record history
    history = DrawHistory(
        customer_id=current_member.customer_id,
        draw_id=draw.draw_id,
        merchant_id=current_member.merchant_id,
        points_spent=draw.entry_cost_points,
        prize_type=selected_prize.get("type", "nothing"),
        prize_value=selected_prize,
    )
    
    db.add(history)
    await db.commit()
    await db.refresh(history)
    
    # 9. Format prize description
    prize_desc = "Better luck next time!"
    if selected_prize.get("type") == "points":
        prize_desc = f"You won {selected_prize.get('value')} points!"
    elif selected_prize.get("type") == "voucher":
        prize_desc = f"You won a voucher!"
    elif selected_prize.get("type") == "reward":
        prize_desc = f"You won a reward!"
    
    return DrawResultResponse(
        history_id=history.history_id,
        draw_id=history.draw_id,
        customer_id=history.customer_id,
        points_spent=history.points_spent,
        prize_type=history.prize_type.value,
        prize_value=history.prize_value,
        drawn_at=history.drawn_at,
        prize_description=prize_desc,
    )


@router.get("/draw-history", response_model=DrawHistoryResponse)
async def get_draw_history(
    current_member: Customer = Depends(get_current_member),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db_read)
):
    """
    Get member's lucky draw history
    """
    # Get history
    offset = (page - 1) * page_size
    result = await db.execute(
        select(DrawHistory).where(
            DrawHistory.customer_id == current_member.customer_id
        ).order_by(desc(DrawHistory.drawn_at))
        .limit(page_size)
        .offset(offset)
    )
    history_items = result.scalars().all()
    
    # Count total
    count_result = await db.execute(
        select(func.count()).select_from(DrawHistory).where(
            DrawHistory.customer_id == current_member.customer_id
        )
    )
    total = count_result.scalar()
    
    # Calculate total points spent
    sum_result = await db.execute(
        select(func.sum(DrawHistory.points_spent)).where(
            DrawHistory.customer_id == current_member.customer_id
        )
    )
    total_points_spent = sum_result.scalar() or 0
    
    items = [
        DrawResultResponse(
            history_id=h.history_id,
            draw_id=h.draw_id,
            customer_id=h.customer_id,
            points_spent=h.points_spent,
            prize_type=h.prize_type.value,
            prize_value=h.prize_value,
            drawn_at=h.drawn_at,
            prize_description=f"Prize: {h.prize_type.value}",
        )
        for h in history_items
    ]
    
    return DrawHistoryResponse(
        total=total,
        total_points_spent=total_points_spent,
        items=items,
    )


@router.get("/challenges", response_model=ChallengeListResponse)
async def get_challenges(
    current_member: Customer = Depends(get_current_member),
    db: AsyncSession = Depends(get_db_read)
):
    """
    Get active challenges with user progress
    """
    now = datetime.utcnow()
    
    # Get active challenges
    result = await db.execute(
        select(Challenge).where(
            and_(
                Challenge.merchant_id == current_member.merchant_id,
                Challenge.is_active == True,
                Challenge.valid_from <= now,
                Challenge.valid_until >= now
            )
        ).order_by(Challenge.created_at)
    )
    challenges = result.scalars().all()
    
    active_list = []
    completed_list = []
    
    for challenge in challenges:
        # Get user progress
        progress_result = await db.execute(
            select(ChallengeProgress).where(
                and_(
                    ChallengeProgress.customer_id == current_member.customer_id,
                    ChallengeProgress.challenge_id == challenge.challenge_id
                )
            )
        )
        progress = progress_result.scalar_one_or_none()
        
        current_value = progress.current_value if progress else 0
        is_completed = progress.is_completed if progress else False
        is_claimed = progress.is_claimed if progress else False
        progress_pct = (current_value / challenge.target_value * 100) if challenge.target_value > 0 else 0
        
        challenge_resp = ChallengeResponse(
            challenge_id=challenge.challenge_id,
            merchant_id=challenge.merchant_id,
            name=challenge.name,
            description=challenge.description,
            image_url=challenge.image_url,
            challenge_type=challenge.challenge_type,
            target_value=challenge.target_value,
            reward_points=challenge.reward_points,
            valid_from=challenge.valid_from,
            valid_until=challenge.valid_until,
            is_active=challenge.is_active,
            current_value=current_value,
            progress_percentage=round(progress_pct, 2),
            is_completed=is_completed,
            is_claimed=is_claimed,
        )
        
        if is_completed:
            completed_list.append(challenge_resp)
        else:
            active_list.append(challenge_resp)
    
    return ChallengeListResponse(
        total=len(challenges),
        active_challenges=active_list,
        completed_challenges=completed_list,
    )


@router.post("/challenges/{challenge_id}/claim", status_code=status.HTTP_204_NO_CONTENT)
async def claim_challenge_reward(
    challenge_id: int,
    current_member: Customer = Depends(get_current_member),
    db: AsyncSession = Depends(get_db_write)
):
    """
    Claim completed challenge reward
    """
    # Get challenge
    challenge_result = await db.execute(
        select(Challenge).where(
            and_(
                Challenge.challenge_id == challenge_id,
                Challenge.merchant_id == current_member.merchant_id
            )
        )
    )
    challenge = challenge_result.scalar_one_or_none()
    
    if not challenge:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Challenge not found"
        )
    
    # Get progress
    progress_result = await db.execute(
        select(ChallengeProgress).where(
            and_(
                ChallengeProgress.customer_id == current_member.customer_id,
                ChallengeProgress.challenge_id == challenge_id
            )
        )
    )
    progress = progress_result.scalar_one_or_none()
    
    if not progress or not progress.is_completed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Challenge not completed"
        )
    
    if progress.is_claimed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Reward already claimed"
        )
    
    # Award points
    balance_result = await db.execute(
        select(BalanceCache).where(BalanceCache.customer_id == current_member.customer_id)
    )
    balance = balance_result.scalar_one_or_none()
    
    if balance:
        balance.available_points += challenge.reward_points
        balance.total_earned += challenge.reward_points
    
    # Mark as claimed
    progress.is_claimed = True
    progress.claimed_at = datetime.utcnow()
    
    await db.commit()
    return None
