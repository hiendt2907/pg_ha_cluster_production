from pydantic import BaseModel, EmailStr
from typing import Optional, List
from uuid import UUID
from datetime import datetime

class AccountOut(BaseModel):
    id: UUID
    user_id: UUID
    point_code: str
    balance_bigint: int
    withheld_bigint: int
    class Config:
        from_attributes = True

class UserCreate(BaseModel):
    external_id: Optional[str] = None
    email: EmailStr
    phone: Optional[str] = None
    reward_metadata: Optional[dict] = None

class UserUpdate(BaseModel):
    email: Optional[EmailStr] = None
    phone: Optional[str] = None
    reward_metadata: Optional[dict] = None

class UserOut(BaseModel):
    id: UUID
    external_id: Optional[str]
    email: EmailStr
    phone: Optional[str]
    reward_metadata: Optional[dict] = None
    accounts: Optional[List[AccountOut]] = []
    class Config:
        from_attributes = True

class AccountBase(BaseModel):
    point_code: str = "LOY"


class AccountCreate(AccountBase):
    user_id: UUID


class AccountRead(AccountBase):
    id: UUID
    user_id: UUID
    balance_bigint: int
    withheld_bigint: int
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True

