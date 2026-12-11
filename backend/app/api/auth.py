from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select

from app.api.deps import DbDep
from app.schemas import TokenOut
from app.security import create_access_token, verify_password
from app.models import User

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenOut)
def login(db: DbDep, form_data: OAuth2PasswordRequestForm = Depends()):
    user = db.scalars(select(User).where(User.username == form_data.username)).first()
    if not user or not verify_password(form_data.password, user.hashed_password):
        raise HTTPException(status_code=400, detail="用户名或密码错误")
    token = create_access_token(user.username, user.role)
    return TokenOut(
        access_token=token,
        role=user.role,
        username=user.username,
        display_name=user.display_name or user.username,
    )