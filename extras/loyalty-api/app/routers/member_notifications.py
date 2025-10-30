"""
Member Notifications Router
GET /api/v1/member/notifications - Get notification list
PUT /api/v1/member/notifications/read - Mark as read
POST /api/v1/member/notifications/register-token - Register push token
DELETE /api/v1/member/notifications/token/{token_id} - Remove push token
"""
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, func, desc, update
from datetime import datetime

from app.database import get_db_read, get_db_write
from app.models import Customer, NotificationMessage, PushToken
from app.schemas.notifications import (
    NotificationListResponse,
    NotificationResponse,
    MarkAsReadRequest,
    RegisterPushTokenRequest,
    PushTokenResponse,
)
from app.dependencies import get_current_member


router = APIRouter(prefix="/api/v1/member/notifications", tags=["Member Notifications"])


@router.get("", response_model=NotificationListResponse)
async def get_notifications(
    current_member: Customer = Depends(get_current_member),
    unread_only: bool = Query(False, description="Show only unread"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db_read)
):
    """
    Get member's notification list
    """
    # Build query
    query = select(NotificationMessage).where(
        NotificationMessage.customer_id == current_member.customer_id
    )
    
    if unread_only:
        query = query.where(NotificationMessage.is_read == False)
    
    # Count unread
    unread_count_result = await db.execute(
        select(func.count()).select_from(NotificationMessage).where(
            and_(
                NotificationMessage.customer_id == current_member.customer_id,
                NotificationMessage.is_read == False
            )
        )
    )
    unread_count = unread_count_result.scalar()
    
    # Count total
    count_result = await db.execute(
        select(func.count()).select_from(NotificationMessage).where(
            query.whereclause
        )
    )
    total = count_result.scalar()
    
    # Get paginated messages
    offset = (page - 1) * page_size
    messages_result = await db.execute(
        query.order_by(desc(NotificationMessage.created_at))
        .limit(page_size)
        .offset(offset)
    )
    messages = messages_result.scalars().all()
    
    items = [
        NotificationResponse(
            message_id=msg.message_id,
            merchant_id=msg.merchant_id,
            customer_id=msg.customer_id,
            type=msg.type.value,
            title=msg.title,
            content=msg.content,
            image_url=msg.image_url,
            deep_link=msg.deep_link,
            action_data=msg.action_data,
            is_read=msg.is_read,
            read_at=msg.read_at,
            created_at=msg.created_at,
        )
        for msg in messages
    ]
    
    return NotificationListResponse(
        total=total,
        unread_count=unread_count,
        page=page,
        page_size=page_size,
        items=items,
    )


@router.put("/read", status_code=status.HTTP_204_NO_CONTENT)
async def mark_as_read(
    payload: MarkAsReadRequest,
    current_member: Customer = Depends(get_current_member),
    db: AsyncSession = Depends(get_db_write)
):
    """
    Mark notifications as read
    """
    await db.execute(
        update(NotificationMessage)
        .where(
            and_(
                NotificationMessage.message_id.in_(payload.message_ids),
                NotificationMessage.customer_id == current_member.customer_id,
                NotificationMessage.is_read == False
            )
        )
        .values(is_read=True, read_at=datetime.utcnow())
    )
    await db.commit()
    return None


@router.post("/register-token", response_model=PushTokenResponse, status_code=status.HTTP_201_CREATED)
async def register_push_token(
    payload: RegisterPushTokenRequest,
    current_member: Customer = Depends(get_current_member),
    db: AsyncSession = Depends(get_db_write)
):
    """
    Register device push notification token
    """
    # Check if token already exists
    result = await db.execute(
        select(PushToken).where(
            and_(
                PushToken.customer_id == current_member.customer_id,
                PushToken.device_token == payload.device_token
            )
        )
    )
    existing_token = result.scalar_one_or_none()
    
    if existing_token:
        # Update existing token
        existing_token.device_type = payload.device_type
        existing_token.device_info = payload.device_info
        existing_token.is_active = True
        existing_token.last_used_at = datetime.utcnow()
        await db.commit()
        await db.refresh(existing_token)
        
        return PushTokenResponse(
            token_id=existing_token.token_id,
            customer_id=existing_token.customer_id,
            device_token=existing_token.device_token,
            device_type=existing_token.device_type,
            is_active=existing_token.is_active,
            created_at=existing_token.created_at,
            last_used_at=existing_token.last_used_at,
        )
    
    # Create new token
    new_token = PushToken(
        customer_id=current_member.customer_id,
        device_token=payload.device_token,
        device_type=payload.device_type,
        device_info=payload.device_info,
        is_active=True,
        last_used_at=datetime.utcnow(),
    )
    
    db.add(new_token)
    await db.commit()
    await db.refresh(new_token)
    
    return PushTokenResponse(
        token_id=new_token.token_id,
        customer_id=new_token.customer_id,
        device_token=new_token.device_token,
        device_type=new_token.device_type,
        is_active=new_token.is_active,
        created_at=new_token.created_at,
        last_used_at=new_token.last_used_at,
    )


@router.delete("/token/{token_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_push_token(
    token_id: int,
    current_member: Customer = Depends(get_current_member),
    db: AsyncSession = Depends(get_db_write)
):
    """
    Remove/deactivate push token
    """
    result = await db.execute(
        select(PushToken).where(
            and_(
                PushToken.token_id == token_id,
                PushToken.customer_id == current_member.customer_id
            )
        )
    )
    token = result.scalar_one_or_none()
    
    if not token:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Token not found"
        )
    
    token.is_active = False
    await db.commit()
    return None
