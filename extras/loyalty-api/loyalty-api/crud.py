from sqlalchemy.orm import Session
from fastapi import HTTPException, status
import models, schemas
from sqlalchemy.exc import IntegrityError

def create_user(db: Session, payload: schemas.UserCreate):
    # Validate uniq email/external_id
    if db.query(models.User).filter(models.User.email == payload.email).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="email already exists")

    if payload.external_id:
        if db.query(models.User).filter(models.User.external_id == payload.external_id).first():
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="external_id already exists")

    user = models.User(
        external_id=payload.external_id,
        email=payload.email,
        phone=payload.phone,
        reward_metadata=payload.reward_metadata or {}
    )

    try:
        db.add(user)
        db.flush()   # get user.id without committing

        # create default LOY account for the user
        account = models.Account(user_id=user.id, point_code="LOY", balance_bigint=0, withheld_bigint=0)
        db.add(account)
        db.flush()

        # create snapshot row
        snapshot = models.AccountSnapshot(account_id=account.id, balance=0, withheld=0, last_ledger_id=None)
        db.add(snapshot)

        # audit log entry
        log = models.AuditLog(actor="system", action="user.create", target_id=user.id, payload={"email": user.email})
        db.add(log)

        db.commit()
        db.refresh(user)
        db.refresh(account)
        return user, account
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="DB integrity error creating user")

def get_user(db: Session, user_id: str):
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="user not found")
    return user

def get_user_by_external(db: Session, external_id: str):
    return db.query(models.User).filter(models.User.external_id == external_id).first()

def update_user(db: Session, user_id: str, payload: schemas.UserUpdate):
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="user not found")

    if payload.email and payload.email != user.email:
        if db.query(models.User).filter(models.User.email == payload.email).first():
            raise HTTPException(status_code=409, detail="email already in use")

    if payload.email:
        user.email = payload.email
    if payload.phone is not None:
        user.phone = payload.phone
    if payload.reward_metadata is not None:
        # merge reward_metadata if needed, here we replace
        user.reward_metadata = payload.reward_metadata

    # audit
    log = models.AuditLog(actor="system", action="user.update", target_id=user.id, payload={"updated_fields": payload.dict(exclude_none=True)})
    db.add(log)
    db.commit()
    db.refresh(user)
    return user

def soft_delete_user(db: Session, user_id: str, actor: str = "system", reason: str = None):
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="user not found")
    # soft-delete via reward_metadata flag (no schema change)
    meta = user.reward_metadata or {}
    meta["_deleted"] = True
    meta["_deleted_by"] = actor
    if reason:
        meta["_deleted_reason"] = reason
    user.reward_metadata = meta
    log = models.AuditLog(actor=actor, action="user.soft_delete", target_id=user.id, payload={"reason": reason})
    db.add(log)
    db.commit()
    return {"ok": True}

