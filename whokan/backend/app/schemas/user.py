from pydantic import BaseModel, EmailStr, Field
from typing import List, Optional
from uuid import UUID

from app.schemas.skill import Skill


# Lowest helped_count for each rank, highest first.
RANKS = [(20, "Master"), (10, "Expert"), (5, "Skilled"), (1, "Helper")]


def rank(helped_count: int) -> str:
    return next((name for lowest, name in RANKS if helped_count >= lowest), "Newcomer")


class UserBase(BaseModel):
    email: EmailStr
    name: str = Field(..., min_length=1, max_length=100)
    title: Optional[str] = Field(None, max_length=200)
    company: Optional[str] = Field(None, max_length=200)


class UserCreate(UserBase):
    password: str


class UserUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    title: Optional[str] = Field(None, max_length=200)
    company: Optional[str] = Field(None, max_length=200)


class ProfileSkill(Skill):
    endorsements: int = 0
    endorsed: bool = False  # by the person asking


class AccountDeletion(BaseModel):
    password: str


class PasswordForgotten(BaseModel):
    email: EmailStr


class PasswordReset(BaseModel):
    token: str = Field(max_length=2000)
    password: str = Field(min_length=8, max_length=200)


class EmailConfirmation(BaseModel):
    token: str = Field(max_length=2000)


class UserInDBBase(UserBase):
    id: UUID
    skills: List[ProfileSkill] = []
    helped_count: int = 0
    rank: str = "Newcomer"
    is_admin: bool = False


class UserInDB(UserInDBBase):
    hashed_password: str


class User(UserInDBBase):
    email: Optional[EmailStr] = None  # only shown to its owner
    email_verified: Optional[bool] = None  # likewise; None when the site sends no email
