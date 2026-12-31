# app/api/endpoints/auth.py
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app import mail
from app.core.config import settings
from app.core.ratelimit import check, per_visitor
from app.core.security import (
    create_access_token, get_password_hash, read_mail_token, same_password_mark, verify_password)
from app.db.session import get_user_by_email
from app.db.database import get_db
from app.db.models import User
from app.schemas.token import Token
from app.schemas.user import EmailConfirmation, PasswordForgotten, PasswordReset

router = APIRouter()


@router.post("/login", response_model=Token, dependencies=[per_visitor("login", 20, 300)])
def login_access_token(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db)
) -> Any:
    """
    OAuth2 compatible token login, get an access token for future requests
    """
    check("login-account", form_data.username.lower(), 10, 900)
    user = get_user_by_email(db=db, email=form_data.username)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not verify_password(form_data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise HTTPException(status_code=403, detail="This account has been suspended")

    access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    return {
        "access_token": create_access_token(
            user, expires_delta=access_token_expires
        ),
        "token_type": "bearer",
    }


@router.post("/forgot", status_code=202, dependencies=[per_visitor("forgot", 10, 3600)])
def forgot_password(body: PasswordForgotten, background: BackgroundTasks) -> Any:
    """
    Email a link for choosing a new password. The answer is the same whether
    or not there is an account.
    """
    if not mail.enabled() and settings.ENVIRONMENT != "development":
        raise HTTPException(status_code=503, detail="This site can't send email right now")
    if mail.allowed_to(body.email):
        background.add_task(mail.send_reset, body.email)
    return {"detail": "If there's an account with that address, an email is on its way."}


def _expired() -> HTTPException:
    return HTTPException(status_code=400, detail="This link has expired or was used already. Please ask for a new one.")


@router.post("/reset", status_code=204, response_class=Response, dependencies=[per_visitor("reset", 20, 3600)])
def reset_password(body: PasswordReset, db: Session = Depends(get_db)) -> None:
    """
    Choose a new password with the link from an email. Signs out everywhere.
    """
    claims = read_mail_token("reset", body.token)
    # Locked, so that a link used twice at once still works only once.
    user = db.get(User, UUID(claims["sub"]), with_for_update=True) if claims else None
    if not user or not user.is_active or user.email != claims["email"] or not same_password_mark(user, claims["pw"]):
        raise _expired()
    user.hashed_password = get_password_hash(body.password)
    user.email_verified_at = user.email_verified_at or datetime.now(timezone.utc)  # the link got there
    db.commit()


@router.post("/confirm", status_code=204, response_class=Response, dependencies=[per_visitor("confirm", 20, 3600)])
def confirm_email(body: EmailConfirmation, db: Session = Depends(get_db)) -> None:
    """
    Confirm an email address with the link sent to it
    """
    claims = read_mail_token("confirm", body.token)
    user = db.get(User, UUID(claims["sub"])) if claims else None
    if not user or user.email != claims["email"]:
        raise _expired()
    if not user.email_verified_at:
        user.email_verified_at = datetime.now(timezone.utc)
        db.commit()
