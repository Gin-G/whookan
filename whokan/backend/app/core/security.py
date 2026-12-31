import hashlib
import hmac
from datetime import datetime, timedelta
from typing import Optional

import jwt
from passlib.context import CryptContext

from app.core.config import settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

ALGORITHM = "HS256"


def create_access_token(
    user, expires_delta: Optional[timedelta] = None
) -> str:
    """A sign-in. Changing the password ends it."""
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(
            minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES
        )
    to_encode = {"exp": expire, "sub": user.email, "pw": password_mark(user)}
    encoded_jwt = jwt.encode(to_encode, settings.SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt


def password_mark(user) -> str:
    """Changes whenever the password does, without revealing its hash."""
    return hmac.new(settings.SECRET_KEY.encode(), user.hashed_password.encode(), hashlib.sha256).hexdigest()[:32]


def same_password_mark(user, mark) -> bool:
    return isinstance(mark, str) and hmac.compare_digest(password_mark(user).encode(), mark.encode())


def create_mail_token(purpose: str, user, hours: int) -> str:
    """For a link in an email. Its audience keeps it from working as a sign-in, or for another purpose."""
    return jwt.encode({
        "exp": datetime.utcnow() + timedelta(hours=hours), "aud": f"mail:{purpose}",
        "sub": str(user.id), "email": user.email, "pw": password_mark(user),
    }, settings.SECRET_KEY, algorithm=ALGORITHM)


def read_mail_token(purpose: str, token: str) -> Optional[dict]:
    try:
        return jwt.decode(token, settings.SECRET_KEY, algorithms=[ALGORITHM], audience=f"mail:{purpose}",
                          options={"require": ["exp", "aud", "sub"]})
    except jwt.PyJWTError:
        return None


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def get_password_hash(password: str) -> str:
    return pwd_context.hash(password)
