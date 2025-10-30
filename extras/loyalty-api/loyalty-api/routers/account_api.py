from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from database import get_db
from models import Account, User
from schemas import AccountCreate, AccountRead
from typing import List
from uuid import UUID
from datetime import datetime

router = APIRouter(prefix="/v1/accounts", tags=["accounts"])


# 1. Create account
@router.post("/", response_model=AccountRead)
def create_account(payload: AccountCreate, db: Session = Depends(get_db)):
    # Check user exists
    user = db.query(User).filter(User.id == payload.user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    # Check if account already exists for this point_code
    existing = db.query(Account).filter(
        Account.user_id == payload.user_id,
        Account.point_code == payload.point_code
    ).first()
    if existing:
        raise HTTPException(status_code=400, detail="Account already exists for this user and point code")

    account = Account(
        user_id=payload.user_id,
        point_code=payload.point_code,
        balance_bigint=0,
        withheld_bigint=0,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )

    db.add(account)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="Failed to create account due to integrity error")

    db.refresh(account)
    return account


# 2. Get all accounts
@router.get("/", response_model=List[AccountRead])
def list_accounts(db: Session = Depends(get_db), limit: int = 20, offset: int = 0):
    accounts = db.query(Account).offset(offset).limit(limit).all()
    return accounts


# 3. Get account by id
@router.get("/{account_id}", response_model=AccountRead)
def get_account(account_id: UUID, db: Session = Depends(get_db)):
    account = db.query(Account).filter(Account.id == account_id).first()
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    return account


# 4. Delete account
@router.delete("/{account_id}")
def delete_account(account_id: UUID, db: Session = Depends(get_db)):
    account = db.query(Account).filter(Account.id == account_id).first()
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")

    db.delete(account)
    db.commit()
    return {"status": "deleted", "id": str(account_id)}

