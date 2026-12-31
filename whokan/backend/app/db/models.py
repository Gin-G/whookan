from sqlalchemy import (
    Boolean, Column, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, String, Table, Text, false, true)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import declarative_base, relationship
from sqlalchemy.sql import func
import uuid

Base = declarative_base()

# Association table for many-to-many relationship between users and skills
user_skills = Table(
    'user_skills',
    Base.metadata,
    Column('user_id', UUID(as_uuid=True), ForeignKey('app_users.id'), primary_key=True),
    Column('skill_id', UUID(as_uuid=True), ForeignKey('skills.id'), primary_key=True)
)

class User(Base):
    __tablename__ = "app_users"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email = Column(String, unique=True, index=True, nullable=False)
    name = Column(String, nullable=False)
    title = Column(String)
    company = Column(String)
    hashed_password = Column(String, nullable=False)
    helped_count = Column(Integer, default=0)
    is_admin = Column(Boolean, nullable=False, default=False, server_default=false())
    is_active = Column(Boolean, nullable=False, default=True, server_default=true())
    email_verified_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    # Relationships
    skills = relationship("Skill", secondary=user_skills, back_populates="users")
    help_requests_created = relationship("HelpRequest", foreign_keys="HelpRequest.requester_id", back_populates="requester")
    help_requests_helping = relationship("HelpRequest", foreign_keys="HelpRequest.helper_id", back_populates="helper")

class Skill(Base):
    __tablename__ = "skills"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String, unique=True, nullable=False, index=True)
    key = Column(String, unique=True, nullable=False, index=True)  # see skill_key()
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    # Relationships
    users = relationship("User", secondary=user_skills, back_populates="skills")

class Endorsement(Base):
    """A colleague vouching for a skill on someone's profile."""
    __tablename__ = "endorsements"
    __table_args__ = (ForeignKeyConstraint(
        ["user_id", "skill_id"], ["user_skills.user_id", "user_skills.skill_id"], ondelete="CASCADE"),)

    user_id = Column(UUID(as_uuid=True), primary_key=True)
    skill_id = Column(UUID(as_uuid=True), primary_key=True)
    endorser_id = Column(UUID(as_uuid=True), ForeignKey("app_users.id", ondelete="CASCADE"), primary_key=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (Index("ix_notifications_user_id_created_at", "user_id", "created_at"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("app_users.id", ondelete="CASCADE"), nullable=False)
    text = Column(String, nullable=False)
    link = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    read_at = Column(DateTime(timezone=True))


class HelpRequest(Base):
    __tablename__ = "help_requests"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    skill_id = Column(UUID(as_uuid=True), ForeignKey('skills.id'), nullable=False)
    description = Column(Text)
    status = Column(String, default="open")  # open, in_progress, completed, cancelled
    requester_id = Column(UUID(as_uuid=True), ForeignKey('app_users.id'), nullable=False)
    addressed_to_id = Column(UUID(as_uuid=True), ForeignKey('app_users.id'), nullable=True)  # null: anyone
    helper_id = Column(UUID(as_uuid=True), ForeignKey('app_users.id'), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    # Relationships
    requester = relationship("User", foreign_keys=[requester_id], back_populates="help_requests_created")
    helper = relationship("User", foreign_keys=[helper_id], back_populates="help_requests_helping")
    addressed_to = relationship("User", foreign_keys=[addressed_to_id])
    skill = relationship("Skill")


# ---------------------------------------------------------------------------
# Forum
# ---------------------------------------------------------------------------

class ForumPost(Base):
    __tablename__ = "forum_posts"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    skill_id = Column(UUID(as_uuid=True), ForeignKey("skills.id"), nullable=False)
    author_id = Column(UUID(as_uuid=True), ForeignKey("app_users.id"), nullable=False)
    title = Column(String, nullable=False)
    body = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    edited_at = Column(DateTime(timezone=True))

    skill = relationship("Skill")
    author = relationship("User")
    comments = relationship("PostComment", back_populates="post", cascade="all, delete-orphan")
    votes = relationship("PostVote", back_populates="post", cascade="all, delete-orphan")


class PostComment(Base):
    __tablename__ = "post_comments"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    post_id = Column(UUID(as_uuid=True), ForeignKey("forum_posts.id"), nullable=False)
    author_id = Column(UUID(as_uuid=True), ForeignKey("app_users.id"), nullable=False)
    body = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    edited_at = Column(DateTime(timezone=True))

    post = relationship("ForumPost", back_populates="comments")
    author = relationship("User")


class PostVote(Base):
    __tablename__ = "post_votes"

    user_id = Column(UUID(as_uuid=True), ForeignKey("app_users.id"), primary_key=True)
    post_id = Column(UUID(as_uuid=True), ForeignKey("forum_posts.id"), primary_key=True)

    post = relationship("ForumPost", back_populates="votes")
    user = relationship("User")


# ---------------------------------------------------------------------------
# Chat
# ---------------------------------------------------------------------------

class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    skill_id = Column(UUID(as_uuid=True), ForeignKey("skills.id"), nullable=False)
    author_id = Column(UUID(as_uuid=True), ForeignKey("app_users.id"), nullable=False)
    content = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    edited_at = Column(DateTime(timezone=True))

    skill = relationship("Skill")
    author = relationship("User")
