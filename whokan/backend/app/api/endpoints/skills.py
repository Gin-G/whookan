# app/api/endpoints/skills.py
from typing import Any, List
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.endpoints.users import user_out
from app.deps import get_current_user, get_db
from app.db.session import add_skill_to_user, skill_key
from app.db.models import User
from app.db.models import Skill as SkillModel
from app.schemas.skill import Skill, SkillCreate, BulkSkillImport
from app.schemas.user import User as UserSchema

router = APIRouter()


@router.post("", response_model=UserSchema)
def create_skill(
    skill_in: SkillCreate, 
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
) -> Any:
    """
    Create new skill
    """
    # Check if user already has this skill
    if skill_key(skill_in.name) in [skill.key for skill in current_user.skills]:
        raise HTTPException(
            status_code=400,
            detail="Skill already exists for this user",
        )
    
    # Add skill to user (this will create the skill if it doesn't exist)
    add_skill_to_user(db, current_user, skill_in.name)
    
    # Refresh user to get updated skills
    db.refresh(current_user)
    
    return user_out(current_user)


@router.post("/bulk", response_model=UserSchema)
def create_skills_bulk(
    bulk_import: BulkSkillImport, 
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
) -> Any:
    """
    Import multiple skills at once
    """
    # Parse the input string based on format
    if bulk_import.format == "csv":
        # Split by comma and trim whitespace
        skill_names = [s.strip() for s in bulk_import.skills.split(",") if s.strip()]
    else:  # newline format
        # Split by newline and trim whitespace
        skill_names = [s.strip() for s in bulk_import.skills.split("\n") if s.strip()]
    
    # Other spellings of a skill the user has are skipped
    for skill_name in skill_names:
        add_skill_to_user(db, current_user, skill_name)
    
    # Refresh user to get updated skills
    db.refresh(current_user)
    
    return user_out(current_user)


@router.delete("/{skill_id}", response_model=UserSchema)
def delete_skill(
    skill_id: UUID, 
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
) -> Any:
    """
    Delete a skill from current user
    """
    # Find the skill to remove
    skill_to_remove = None
    for skill in current_user.skills:
        if str(skill.id) == str(skill_id):
            skill_to_remove = skill
            break
    
    if not skill_to_remove:
        raise HTTPException(
            status_code=404,
            detail="Skill not found for this user"
        )
    
    # Remove skill from user
    current_user.skills.remove(skill_to_remove)
    db.commit()
    db.refresh(current_user)
    
    return user_out(current_user)