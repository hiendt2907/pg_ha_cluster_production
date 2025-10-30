"""
Notification Schemas
"""
from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime


class NotificationResponse(BaseModel):
    """Notification message"""
    message_id: int
    merchant_id: Optional[int]
    customer_id: int
    type: str
    title: str
    content: Optional[str]
    image_url: Optional[str]
    deep_link: Optional[str]
    action_data: Optional[dict]
    is_read: bool
    read_at: Optional[datetime]
    created_at: datetime
    
    class Config:
        from_attributes = True


class NotificationListResponse(BaseModel):
    """Paginated notifications"""
    total: int
    unread_count: int
    page: int
    page_size: int
    items: list[NotificationResponse]


class MarkAsReadRequest(BaseModel):
    """Mark notification as read"""
    message_ids: list[int] = Field(..., description="List of message IDs to mark as read")


class RegisterPushTokenRequest(BaseModel):
    """Register push notification token"""
    device_token: str = Field(..., min_length=10, description="FCM/APNS device token")
    device_type: str = Field(..., pattern=r"^(ios|android)$")
    device_info: Optional[dict] = Field(
        None,
        description="Device metadata: {model, os_version, app_version}"
    )


class PushTokenResponse(BaseModel):
    """Push token record"""
    token_id: int
    customer_id: int
    device_token: str
    device_type: str
    is_active: bool
    created_at: datetime
    last_used_at: Optional[datetime]
    
    class Config:
        from_attributes = True
