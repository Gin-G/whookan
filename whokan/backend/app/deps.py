from typing import Generator, Optional

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jwt.exceptions import PyJWTError
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import ALGORITHM, same_password_mark
from app.db.database import SessionLocal
from app.db.session import get_user_by_email
from app.schemas.token import TokenPayload

oauth2_scheme = OAuth2PasswordBearer(tokenUrl=f"{settings.API_V1_STR}/auth/login")


def get_db() -> Generator[Session, None, None]:
    """
    Database dependency to get DB session
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def read_token(db: Session, token: str):
    """
    Whether a sign-in token is genuine, and the user it is for: (False, None),
    (True, None) when the account is gone, or (True, user)
    """
    try:
        token_data = TokenPayload(**jwt.decode(token, settings.SECRET_KEY, algorithms=[ALGORITHM]))
    except (PyJWTError, ValidationError):
        return False, None
    user = get_user_by_email(db=db, email=token_data.sub)
    if user and not same_password_mark(user, token_data.pw):
        return False, None  # signed in before the password changed
    return True, user


def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)):
    genuine, user = read_token(db, token)
    if not genuine:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="This account has been suspended")
    return user


def get_admin(user=Depends(get_current_user)):
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="Only admins can do this")
    return user


def require_author(item, user) -> None:
    if item.author_id != user.id:
        raise HTTPException(status_code=403, detail="You can only edit what you wrote")


def require_author_or_admin(item, user) -> None:
    if item.author_id != user.id and not user.is_admin:
        raise HTTPException(status_code=403, detail="You can only delete what you wrote")
