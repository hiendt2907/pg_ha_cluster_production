"""
Gamification Schemas
"""
from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime


class LuckyDrawResponse(BaseModel):
    """Lucky draw campaign"""
    draw_id: int
    merchant_id: int
    name: str
    description: Optional[str]
    image_url: Optional[str]
    entry_cost_points: int
    prizes: dict  # Prize configuration
    max_draws_per_day: Optional[int]
    max_draws_per_user: Optional[int]
    valid_from: datetime
    valid_until: datetime
    is_active: bool
    
    # Computed fields
    user_draws_today: int = 0
    user_total_draws: int = 0
    can_play: bool = True
    
    class Config:
        from_attributes = True


class SpinWheelRequest(BaseModel):
    """Spin wheel / lucky draw"""
    draw_id: int


class DrawResultResponse(BaseModel):
    """Lucky draw result"""
    history_id: int
    draw_id: int
    customer_id: int
    points_spent: int
    prize_type: str  # "points" | "voucher" | "reward" | "nothing"
    prize_value: Optional[dict]
    drawn_at: datetime
    
    # Human-readable prize description
    prize_description: str = "Better luck next time!"
    
    class Config:
        from_attributes = True


class DrawHistoryResponse(BaseModel):
    """Customer's draw history"""
    total: int
    total_points_spent: int
    items: list[DrawResultResponse]


class ChallengeResponse(BaseModel):
    """Challenge campaign"""
    challenge_id: int
    merchant_id: int
    name: str
    description: Optional[str]
    image_url: Optional[str]
    challenge_type: str
    target_value: int
    reward_points: int
    valid_from: datetime
    valid_until: datetime
    is_active: bool
    
    # User progress
    current_value: int = 0
    progress_percentage: float = 0.0
    is_completed: bool = False
    is_claimed: bool = False
    
    class Config:
        from_attributes = True


class ChallengeClaimRequest(BaseModel):
    """Claim challenge reward"""
    challenge_id: int


class ChallengeListResponse(BaseModel):
    """Available challenges"""
    total: int
    active_challenges: list[ChallengeResponse]
    completed_challenges: list[ChallengeResponse]
