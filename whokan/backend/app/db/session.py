import logging
from typing import Optional, List
from sqlalchemy.orm import Session
from sqlalchemy import and_
from app.db.database import SessionLocal
from app.db.models import ChatMessage, ForumPost, HelpRequest, PostComment, PostVote, Skill, User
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

def get_skill_by_name(db: Session, skill_name: str) -> Optional[Skill]:
    """
    Retrieve a skill by name
    """
    return db.query(Skill).filter(Skill.name == skill_name).first()

def get_or_create_skill(db: Session, skill_name: str) -> Skill:
    """
    Get existing skill or create new one
    """
    skill = get_skill_by_name(db, skill_name)
    if not skill:
        skill = Skill(name=skill_name)
        db.add(skill)
        db.commit()
        db.refresh(skill)
    return skill

def get_users_by_skill(db: Session, skill_term: str) -> List[User]:
    """
    Find users who have skills matching the search term
    """
    return db.query(User).join(User.skills).filter(
        Skill.name.ilike(f"%{skill_term}%")
    ).distinct().all()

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
