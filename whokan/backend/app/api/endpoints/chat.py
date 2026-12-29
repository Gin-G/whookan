"""Chat endpoints — one real-time chat room per skill, Discord-style."""
from typing import Any, List
from uuid import UUID, uuid4
import asyncio
import json
import os

import jwt
import redis.asyncio as aioredis
from fastapi import APIRouter, Depends, HTTPException, Query, Response, WebSocket, WebSocketDisconnect
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.ratelimit import allow
from app.core.security import ALGORITHM
from app.db.database import SessionLocal
from app.db.models import ChatMessage, Skill
from app.db.models import User as UserModel
from app.db.session import get_user_by_email, get_user_by_id
from app.deps import get_current_user, get_db, require_author, require_author_or_admin
from app.notify import mentioned, notify, skill_page
from app.schemas.chat import ChatHistoryResponse, ChatMessageEdit, ChatMessageResponse

REDIS_URL = os.environ.get("REDIS_URL", "")

router = APIRouter()

HISTORY_LIMIT = 50
MAX_CONTENT_LENGTH = 1000


# ---------------------------------------------------------------------------
# In-process connection manager (works for single-replica deployment)
# ---------------------------------------------------------------------------

class _ConnectionManager:
    def __init__(self):
        # skill_id (str) → list[WebSocket]
        self._rooms: dict[str, list[WebSocket]] = {}

    def connect(self, ws: WebSocket, skill_id: str) -> None:
        self._rooms.setdefault(skill_id, []).append(ws)

    def disconnect(self, ws: WebSocket, skill_id: str) -> None:
        room = self._rooms.get(skill_id, [])
        if ws in room:
            room.remove(ws)

    async def broadcast(self, payload: dict, skill_id: str) -> None:
        for ws in list(self._rooms.get(skill_id, [])):
            try:
                await ws.send_json(payload)
            except Exception:
                pass


manager = _ConnectionManager()


def _serialize_message(msg: ChatMessage) -> dict:
    return {
        "id": str(msg.id),
        "skill_id": str(msg.skill_id),
        "author_id": str(msg.author_id),
        "author_name": msg.author.name,
        "content": msg.content,
        "created_at": msg.created_at.isoformat(),
        "edited_at": msg.edited_at.isoformat() if msg.edited_at else None,
    }


# ---------------------------------------------------------------------------
# GET /api/v1/skills/{skill_id}/chat/history
# ---------------------------------------------------------------------------

@router.get("/history", response_model=ChatHistoryResponse)
def get_chat_history(
    skill_id: UUID,
    offset: int = Query(0, ge=0),
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Any:
    skill = db.query(Skill).filter(Skill.id == skill_id).first()
    if not skill:
        raise HTTPException(status_code=404, detail="Skill not found")

    messages = (
        db.query(ChatMessage)
        .filter(ChatMessage.skill_id == skill_id)
        .order_by(ChatMessage.created_at.desc())
        .offset(offset)
        .limit(HISTORY_LIMIT)
        .all()
    )
    return {
        "skill_id": skill_id,
        "messages": [_serialize_message(m) for m in reversed(messages)],
    }


# ---------------------------------------------------------------------------
# PUT, DELETE /api/v1/skills/{skill_id}/chat/{message_id}
# Authors edit their own; authors and admins delete. The room sees it at once.
# ---------------------------------------------------------------------------

async def _publish(skill_id: UUID, payload: dict) -> None:
    """Send to everyone in the room, on every replica when Redis is there."""
    if not REDIS_URL:
        await manager.broadcast(payload, str(skill_id))
        return
    async with aioredis.from_url(REDIS_URL) as r:
        await r.publish(f"skill:{skill_id}", json.dumps(payload))


def _get_message_or_404(skill_id: UUID, message_id: UUID, db: Session) -> ChatMessage:
    msg = db.query(ChatMessage).filter(
        ChatMessage.id == message_id, ChatMessage.skill_id == skill_id).first()
    if not msg:
        raise HTTPException(status_code=404, detail="Message not found")
    return msg


@router.put("/{message_id}", response_model=ChatMessageResponse)
async def edit_message(
    skill_id: UUID,
    message_id: UUID,
    edit: ChatMessageEdit,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Any:
    msg = _get_message_or_404(skill_id, message_id, db)
    require_author(msg, current_user)
    msg.content, msg.edited_at = edit.content, func.now()
    db.commit()
    db.refresh(msg)
    await _publish(skill_id, {"type": "edited", **_serialize_message(msg)})
    return _serialize_message(msg)


@router.delete("/{message_id}", status_code=204, response_class=Response)
async def delete_message(
    skill_id: UUID,
    message_id: UUID,
    current_user: UserModel = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    msg = _get_message_or_404(skill_id, message_id, db)
    require_author_or_admin(msg, current_user)
    db.delete(msg)
    db.commit()
    await _publish(skill_id, {"type": "deleted", "id": str(message_id)})


# ---------------------------------------------------------------------------
# WS /api/v1/skills/{skill_id}/chat/ws?token=<jwt>
# ---------------------------------------------------------------------------

async def _relay_from_redis(pubsub, websocket: WebSocket) -> None:
    async for message in pubsub.listen():
        if message["type"] == "message":
            await websocket.send_json(json.loads(message["data"]))


@router.websocket("/ws")
async def websocket_chat(
    skill_id: UUID,
    websocket: WebSocket,
    token: str = Query(...),
) -> None:
    room = str(skill_id)
    with SessionLocal() as db:
        # Resolve the user and the room before accepting the connection
        try:
            payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[ALGORITHM])
            user = get_user_by_email(db, payload.get("sub", ""))
        except Exception:
            user = None
        skill = db.query(Skill).filter(Skill.id == skill_id).first()
        if not user or not user.is_active or not skill:
            await websocket.close(code=1008)
            return
        user_id = user.id

        await websocket.accept()
        messages = (
            db.query(ChatMessage)
            .filter(ChatMessage.skill_id == skill_id)
            .order_by(ChatMessage.created_at.desc())
            .limit(HISTORY_LIMIT)
            .all()
        )
        for msg in reversed(messages):
            await websocket.send_json({"type": "history", **_serialize_message(msg)})

    redis_client = pubsub = relay = None
    if REDIS_URL:
        redis_client = aioredis.from_url(REDIS_URL)
        pubsub = redis_client.pubsub()
        await pubsub.subscribe(f"skill:{room}")
        relay = asyncio.create_task(_relay_from_redis(pubsub, websocket))
    else:
        manager.connect(websocket, room)

    try:
        while True:
            content = (await websocket.receive_text()).strip()
            if not content or len(content) > MAX_CONTENT_LENGTH:
                continue
            if not allow("chat", str(user_id), 30, 60):
                await websocket.send_json({"type": "error", "detail": "You're sending messages too quickly."})
                continue

            # A session per message, so an idle chat holds no database connection
            with SessionLocal() as db:
                user = get_user_by_id(db, user_id)
                skill = db.query(Skill).filter(Skill.id == skill_id).first()
                if not user or not user.is_active or not skill:
                    await websocket.close(code=1008)
                    return
                msg = ChatMessage(id=uuid4(), skill_id=skill_id, author_id=user_id, content=content)
                db.add(msg)
                notify(db, mentioned(db, content), user,
                       f"{user.name} mentioned you in the {skill.name} chat", skill_page("chat", skill))
                db.commit()
                db.refresh(msg)
                payload_out = {"type": "message", **_serialize_message(msg)}
            await _publish(skill_id, payload_out)
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(websocket, room)
        if relay:
            relay.cancel()
            await pubsub.aclose()
            await redis_client.aclose()
