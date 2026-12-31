"""For admins only. Appoint the first with: python -m app.set_admin EMAIL"""
from datetime import datetime
from typing import Any, List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.db.models import ChatMessage, ForumPost, PostComment, Skill, User, user_skills
from app.db.session import delete_user, merge_skills
from app.deps import get_admin, get_db

router = APIRouter(dependencies=[Depends(get_admin)])


class AdminUser(BaseModel):
    id: UUID
    email: str
    name: str
    is_admin: bool
    is_active: bool
    created_at: Optional[datetime]
    email_verified_at: Optional[datetime]

    model_config = ConfigDict(from_attributes=True)


class AdminUserUpdate(BaseModel):
    is_admin: Optional[bool] = None
    is_active: Optional[bool] = None


class AdminSkill(BaseModel):
    id: UUID
    name: str
    users: int


class SkillMerge(BaseModel):
    into: UUID


class Content(BaseModel):
    kind: str
    path: str  # DELETE this, under /skills
    author_name: str
    skill_name: str
    text: str
    created_at: datetime


@router.get("/users", response_model=List[AdminUser])
def list_users(
    search: str = "",
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
) -> Any:
    return db.query(User).filter(or_(
        User.name.icontains(search, autoescape=True), User.email.icontains(search, autoescape=True),
    )).order_by(User.created_at.desc(), User.id).offset(offset).limit(limit).all()


def _other_user(db: Session, user_id: UUID, admin: User) -> User:
    # Also means there is always at least one active admin left.
    if user_id == admin.id:
        raise HTTPException(status_code=400, detail="You can't do this to your own account")
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return user


@router.patch("/users/{user_id}", response_model=AdminUser)
def update_user(
    user_id: UUID,
    update: AdminUserUpdate,
    admin: User = Depends(get_admin),
    db: Session = Depends(get_db),
) -> Any:
    """
    Appoint or dismiss an admin; suspend or restore an account
    """
    user = _other_user(db, user_id, admin)
    for field, value in update.model_dump(exclude_none=True).items():
        setattr(user, field, value)
    db.commit()
    db.refresh(user)
    return user


@router.delete("/users/{user_id}", status_code=204, response_class=Response)
def remove_user(user_id: UUID, admin: User = Depends(get_admin), db: Session = Depends(get_db)) -> None:
    """
    Delete an account and everything its owner wrote
    """
    delete_user(db, _other_user(db, user_id, admin))


@router.get("/skills", response_model=List[AdminSkill])
def list_skills(db: Session = Depends(get_db)) -> Any:
    rows = db.query(Skill.id, Skill.name, func.count(user_skills.c.user_id)).outerjoin(
        user_skills).group_by(Skill.id).order_by(func.lower(Skill.name)).all()
    return [{"id": id_, "name": name, "users": users} for id_, name, users in rows]


@router.post("/skills/{skill_id}/merge", status_code=204, response_class=Response)
def merge_skill(skill_id: UUID, merge: SkillMerge, db: Session = Depends(get_db)) -> None:
    """
    Move everyone and everything from one skill to another, and delete it
    """
    if skill_id == merge.into or not db.get(Skill, skill_id) or not db.get(Skill, merge.into):
        raise HTTPException(status_code=400, detail="Choose two different skills")
    merge_skills(db, skill_id, merge.into)


@router.get("/content", response_model=List[Content])
def recent_content(db: Session = Depends(get_db)) -> Any:
    """
    The latest posts, comments and chat messages, newest first
    """
    def latest(model):
        return db.query(model).order_by(model.created_at.desc()).limit(50)

    def item(kind, thing, skill, path, text):
        return {"kind": kind, "path": f"{skill.id}/{path}", "author_name": thing.author.name,
                "skill_name": skill.name, "text": text[:300], "created_at": thing.created_at}

    items = [item("post", p, p.skill, f"forum/{p.id}", f"{p.title}: {p.body}") for p in latest(ForumPost)]
    items += [item("comment", c, c.post.skill, f"forum/{c.post_id}/comments/{c.id}", c.body)
              for c in latest(PostComment)]
    items += [item("chat message", m, m.skill, f"chat/{m.id}", m.content) for m in latest(ChatMessage)]
    return sorted(items, key=lambda i: i["created_at"], reverse=True)[:50]
