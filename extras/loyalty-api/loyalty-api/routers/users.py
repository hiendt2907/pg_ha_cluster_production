from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
import crud, schemas
from database import get_db
from uuid import UUID

router = APIRouter(prefix="/v1/users", tags=["users"])

@router.post("/", response_model=schemas.UserOut, status_code=status.HTTP_201_CREATED)
def api_create_user(payload: schemas.UserCreate, db: Session = Depends(get_db)):
    user, account = crud.create_user(db, payload)
    # eager load accounts for response
    user = crud.get_user(db, str(user.id))
    return user

@router.get("/{user_id}", response_model=schemas.UserOut)
def api_get_user(user_id: str, db: Session = Depends(get_db)):
    return crud.get_user(db, user_id)

@router.get("/", response_model=list[schemas.UserOut])
def api_find_users(external_id: str | None = None, email: str | None = None, db: Session = Depends(get_db)):
    q = db.query(crud.models.User)
    if external_id:
        q = q.filter(crud.models.User.external_id == external_id)
    if email:
        q = q.filter(crud.models.User.email == email)
    return q.limit(100).all()

@router.patch("/{user_id}", response_model=schemas.UserOut)
def api_update_user(user_id: UUID, payload: schemas.UserUpdate, db: Session = Depends(get_db)):
    return crud.update_user(db, user_id, payload)

@router.delete("/{user_id}", status_code=status.HTTP_200_OK)
def api_delete_user(user_id: str, db: Session = Depends(get_db)):
    return crud.soft_delete_user(db, user_id, actor="admin_api")

