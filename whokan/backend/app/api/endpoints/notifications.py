"""What happened that concerns the current user."""
from datetime import datetime
from typing import Any, List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db.models import Notification, User
from app.deps import get_current_user, get_db

router = APIRouter()


class NotificationOut(BaseModel):
    id: UUID
    text: str
    link: str
    created_at: datetime
    read_at: Optional[datetime]

    model_config = ConfigDict(from_attributes=True)


class Notifications(BaseModel):
    unread: int
    items: List[NotificationOut]


@router.get("", response_model=Notifications)
def read_notifications(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
) -> Any:
    """
    The latest notifications, and how many are unread
    """
    mine = db.query(Notification).filter(Notification.user_id == current_user.id)
    return {
        "unread": mine.filter(Notification.read_at.is_(None)).count(),
        "items": mine.order_by(Notification.created_at.desc()).limit(20).all(),
    }


@router.post("/read", status_code=204, response_class=Response)
def mark_all_read(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
) -> None:
    db.query(Notification).filter(
        Notification.user_id == current_user.id, Notification.read_at.is_(None)
    ).update({"read_at": func.now()}, synchronize_session=False)
    db.commit()
