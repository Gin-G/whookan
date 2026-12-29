import logging
from typing import Optional
from sqlalchemy.orm import Session
from sqlalchemy import literal, or_, select, tuple_
from sqlalchemy.exc import IntegrityError
from app.db.database import SessionLocal
from app.db.models import (
    ChatMessage, Endorsement, ForumPost, HelpRequest, PostComment, PostVote, Skill, User, user_skills)
from app.core.security import get_password_hash

log = logging.getLogger("whokan.db")

def get_user_by_email(db: Session, email: str) -> Optional[User]:
    """
    Retrieve a user by email
    """
    return db.query(User).filter(User.email == email).first()

def get_user_by_id(db: Session, user_id: str) -> Optional[User]:
    """
    Retrieve a user by ID
    """
    return db.query(User).filter(User.id == user_id).first()

def get_skill_by_id(db: Session, skill_id: str) -> Optional[Skill]:
    """
    Retrieve a skill by ID
    """
    return db.query(Skill).filter(Skill.id == skill_id).first()

def skill_key(name: str) -> str:
    """
    What makes two spellings the same skill: "Node.js", "NodeJS" and "node js"
    are one, "C", "C++" and "C#" are three
    """
    return "".join(c for c in name.lower() if c.isalnum() or c in "+#") or name.lower()

def get_or_create_skill(db: Session, skill_name: str) -> Skill:
    """
    Get the skill with this name, however it is spelled, or create it
    """
    key = skill_key(skill_name)
    skill = db.query(Skill).filter(Skill.key == key).first()
    if not skill:
        skill = Skill(name=skill_name, key=key)
        db.add(skill)
        try:
            db.commit()
        except IntegrityError:  # someone else just added it
            db.rollback()
            return db.query(Skill).filter(Skill.key == key).one()
        db.refresh(skill)
    return skill

def find_users(db: Session, skill_term: Optional[str] = None):
    """
    Query for active users, optionally only those with a matching skill
    """
    users = db.query(User).filter(User.is_active)
    if skill_term:
        key = skill_key(skill_term)
        matches = Skill.name.icontains(skill_term, autoescape=True)
        if any(c.isalnum() for c in key):
            matches = or_(matches, Skill.key.contains(key, autoescape=True))
        users = users.filter(User.skills.any(matches))
    return users.order_by(User.helped_count.desc(), User.name, User.id)

def create_user(db: Session, email: str, name: str, password: str, title: str = None, company: str = None) -> User:
    """
    Create a new user
    """
    hashed_password = get_password_hash(password)
    user = User(
        email=email,
        name=name,
        title=title,
        company=company,
        hashed_password=hashed_password
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user

def delete_user(db: Session, user: User) -> None:
    """
    Delete a user and everything they wrote, then skills nobody uses any more
    """
    skill_ids = [skill.id for skill in user.skills]
    mine = {"synchronize_session": False}
    db.query(HelpRequest).filter(HelpRequest.requester_id == user.id).delete(**mine)
    # Requests from others go back to being open to anyone.
    db.query(HelpRequest).filter(
        HelpRequest.helper_id == user.id, HelpRequest.status == "in_progress").update({"status": "open"}, **mine)
    db.query(HelpRequest).filter(HelpRequest.helper_id == user.id).update({"helper_id": None}, **mine)
    db.query(HelpRequest).filter(HelpRequest.addressed_to_id == user.id).update({"addressed_to_id": None}, **mine)
    db.query(ChatMessage).filter(ChatMessage.author_id == user.id).delete(**mine)
    db.query(PostVote).filter(PostVote.user_id == user.id).delete(**mine)
    db.query(PostComment).filter(PostComment.author_id == user.id).delete(**mine)
    for post in db.query(ForumPost).filter(ForumPost.author_id == user.id):
        db.delete(post)  # with its comments and votes
    db.delete(user)
    db.flush()
    for skill in db.query(Skill).filter(Skill.id.in_(skill_ids)):
        used = skill.users or any(
            db.query(model).filter(model.skill_id == skill.id).first()
            for model in (HelpRequest, ForumPost, ChatMessage))
        if not used:
            db.delete(skill)
    db.commit()

def merge_skills(db: Session, old_id, new_id) -> None:
    """
    Move everyone and everything from one skill to another, and delete it
    """
    mine = {"synchronize_session": False}
    have_new = select(user_skills.c.user_id).where(user_skills.c.skill_id == new_id)
    db.execute(user_skills.insert().from_select(["user_id", "skill_id"], select(
        user_skills.c.user_id, literal(new_id, user_skills.c.skill_id.type)
    ).where(user_skills.c.skill_id == old_id, user_skills.c.user_id.not_in(have_new))))
    kept = select(Endorsement.user_id, Endorsement.endorser_id).where(Endorsement.skill_id == new_id)
    db.query(Endorsement).filter(
        Endorsement.skill_id == old_id,
        tuple_(Endorsement.user_id, Endorsement.endorser_id).not_in(kept),
    ).update({"skill_id": new_id}, **mine)
    db.execute(user_skills.delete().where(user_skills.c.skill_id == old_id))  # and leftover endorsements
    for model in (HelpRequest, ForumPost, ChatMessage):
        db.query(model).filter(model.skill_id == old_id).update({"skill_id": new_id}, **mine)
    db.query(Skill).filter(Skill.id == old_id).delete(**mine)
    db.commit()

def add_skill_to_user(db: Session, user: User, skill_name: str):
    """
    Add a skill to a user
    """
    skill = get_or_create_skill(db, skill_name)
    if skill not in user.skills:
        user.skills.append(skill)
        db.commit()

def add_example_data():
    """
    Add example data for testing
    """
    db = SessionLocal()
    try:
        # Check if data already exists
        if db.query(User).first():
            log.info("Example data already exists, skipping...")
            return
            
        # Create users
        users_data = [
            {
                "email": "jane@example.com",
                "password": "password123",
                "name": "Jane Doe",
                "title": "Product Designer",
                "company": "TechCorp",
                "skills": ["UI Design", "User Research", "Prototyping"]
            },
            {
                "email": "michael@example.com",
                "password": "password123",
                "name": "Michael Johnson",
                "title": "Software Engineer", 
                "company": "TechCorp",
                "skills": ["JavaScript", "React", "Node.js"],
                "helped_count": 12
            },
            {
                "email": "sarah@example.com",
                "password": "password123",
                "name": "Sarah Williams",
                "title": "UX Designer",
                "company": "TechCorp",
                "skills": ["UI Design", "Figma", "User Research"],
                "helped_count": 8
            },
        ]
        
        for user_data in users_data:
            # Create user
            user = create_user(
                db=db,
                email=user_data["email"],
                name=user_data["name"],
                password=user_data["password"],
                title=user_data["title"],
                company=user_data["company"]
            )
            
            # Add skills
            for skill_name in user_data["skills"]:
                add_skill_to_user(db, user, skill_name)
            
            # Set helped count if provided
            if "helped_count" in user_data:
                user.helped_count = user_data["helped_count"]
                db.commit()
        
        log.info("Example data added successfully!")
        
    except Exception:
        log.exception("Could not add example data")
        db.rollback()
    finally:
        db.close()
