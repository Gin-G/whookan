"""Tell people about things that concern them. The caller commits."""
import re
from typing import Iterable
from urllib.parse import urlencode
from uuid import uuid4

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db.models import Notification, Skill, User

DASHBOARD = "/dashboard.html"


def skill_page(page: str, skill: Skill, **extra) -> str:
    return f"/{page}.html?" + urlencode({"skill_id": skill.id, "skill_name": skill.name, **extra})


def notify(db: Session, user_ids: Iterable, actor: User, text: str, link: str) -> None:
    """Notify each user once, except the one who did it."""
    for user_id in {u for u in user_ids if u and u != actor.id}:
        db.add(Notification(id=uuid4(), user_id=user_id, text=text[:300], link=link))


def mentioned(db: Session, text: str) -> set:
    """IDs of the people whose full name follows an @ in the text."""
    if "@" not in text:
        return set()
    people = db.query(User.id, User.name).filter(
        User.is_active, func.strpos(func.lower(text), "@" + func.lower(User.name)) > 0).limit(20)
    return {user_id for user_id, name in people
            if re.search(rf"(?<!\w)@{re.escape(name)}(?!\w)", text, re.IGNORECASE)}
