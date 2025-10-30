"""
Authentication Schemas
"""
from pydantic import BaseModel
from typing import Optional


class TokenPayload(BaseModel):
    """JWT Token Payload"""
    sub: str  # Subject (user_id)
    role: str  # User role (customer, merchant, admin)
    exp: Optional[int] = None  # Expiration timestamp
    type: Optional[str] = None  # Token type (access, refresh)
