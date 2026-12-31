# app/api/endpoints/users.py
from collections import defaultdict
from typing import Any, List, Optional
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session, object_session

from app import mail
from app.core.ratelimit import per_user, per_visitor
from app.core.security import verify_password
from app.deps import get_current_user, get_db
from app.db.session import create_user, delete_user, find_users, get_user_by_email
from app.schemas.user import AccountDeletion, rank, User, UserCreate, UserUpdate
from app.db.models import Endorsement, User as UserModel
from app.notify import notify

router = APIRouter()


def users_out(db: Session, users: List[UserModel], viewer: UserModel) -> List[dict]:
    endorsers = defaultdict(set)
    for e in db.query(Endorsement).filter(Endorsement.user_id.in_([u.id for u in users])):
        endorsers[e.user_id, e.skill_id].add(e.endorser_id)
    return [
        {
            "id": user.id,
            "email": user.email if user.id == viewer.id else None,
            "email_verified": bool(user.email_verified_at) if user.id == viewer.id and mail.enabled() else None,
            "name": user.name,
            "title": user.title,
            "company": user.company,
            "skills": [
                {
                    "id": skill.id,
                    "name": skill.name,
                    "endorsements": len(endorsers[user.id, skill.id]),
                    "endorsed": viewer.id in endorsers[user.id, skill.id],
                }
                for skill in user.skills
            ],
            "helped_count": user.helped_count,
            "rank": rank(user.helped_count),
            "is_admin": user.is_admin,
        }
        for user in users
    ]


def user_out(user: UserModel) -> dict:
    """The user, as they see themselves"""
    return users_out(object_session(user), [user], user)[0]


@router.get("/me", response_model=User)
def read_user_me(current_user: UserModel = Depends(get_current_user)) -> Any:
    """
    Get current user
    """
    return user_out(current_user)


@router.put("/me", response_model=User)
def update_user_me(
    user_update: UserUpdate, 
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db)
) -> Any:
    """
    Update current user
    """
    if user_update.name:
        current_user.name = user_update.name
    if user_update.title:
        current_user.title = user_update.title
    if user_update.company:
        current_user.company = user_update.company

    db.commit()
    db.refresh(current_user)
    
    return user_out(current_user)


@router.post("/me/delete", status_code=204, response_class=Response,
             dependencies=[per_user("password", 10, 900)])
def delete_user_me(
    deletion: AccountDeletion,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db)
) -> None:
    """
    Delete the current user's account and everything they wrote
    """
    if not verify_password(deletion.password, current_user.hashed_password):
        raise HTTPException(status_code=403, detail="That password isn't right")
    delete_user(db, current_user)


@router.post("/me/confirmation", status_code=202)
def send_confirmation_again(background: BackgroundTasks, current_user: UserModel = Depends(get_current_user)) -> Any:
    """
    Email the link that confirms the current user's address again
    """
    if not mail.enabled():
        raise HTTPException(status_code=503, detail="This site can't send email right now")
    if not mail.allowed_to(current_user.email):
        raise HTTPException(status_code=429, detail="We've sent a few already. Please look in your spam folder, or try again in an hour.")
    background.add_task(mail.send_confirmation, current_user.id)
    return {"detail": "It's on its way."}


@router.post("/", response_model=User, dependencies=[per_visitor("register", 10, 3600)])
def create_user_endpoint(user_in: UserCreate, background: BackgroundTasks, db: Session = Depends(get_db)) -> Any:
    """
    Create new user
    """
    # Check if user already exists
    existing_user = get_user_by_email(db, user_in.email)
    if existing_user:
        raise HTTPException(
            status_code=400,
            detail="The user with this email already exists in the system",
        )
    
    # Create the user using the CRUD function
    user = create_user(
        db=db,
        email=user_in.email,
        name=user_in.name,
        password=user_in.password,
        title=user_in.title,
        company=user_in.company
    )
    if mail.allowed_to(user.email):
        background.add_task(mail.send_confirmation, user.id)
    
    return user_out(user)


@router.get("/", response_model=List[User])
def read_users(
    skill: Optional[str] = None,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db)
) -> Any:
    """
    Other people, most helpful first. If skill is provided, only those who have it.
    """
    users = find_users(db, skill).filter(UserModel.id != current_user.id).offset(offset).limit(limit).all()
    return users_out(db, users, current_user)


@router.post("/{user_id}/skills/{skill_id}/endorse")
def toggle_endorsement(
    user_id: UUID,
    skill_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db)
) -> Any:
    """
    Vouch for a colleague's skill, or take it back
    """
    if user_id == current_user.id:
        raise HTTPException(status_code=400, detail="You can't endorse yourself")
    user = db.query(UserModel).filter(UserModel.id == user_id, UserModel.is_active).first()
    skill = next((s for s in user.skills if s.id == skill_id), None) if user else None
    if not skill:
        raise HTTPException(status_code=404, detail="Skill not found for this user")
    key = {"user_id": user_id, "skill_id": skill_id, "endorser_id": current_user.id}
    existing = db.get(Endorsement, key)
    if existing:
        db.delete(existing)
    else:
        db.add(Endorsement(**key))
        notify(db, [user_id], current_user, f"{current_user.name} endorsed your {skill.name} skill", "/profile.html")
    db.commit()
    count = db.query(Endorsement).filter(Endorsement.user_id == user_id, Endorsement.skill_id == skill_id).count()
    return {"endorsed": not existing, "endorsements": count}
