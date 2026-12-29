from pydantic import BaseModel, Field
from uuid import UUID
from datetime import datetime
from typing import List, Optional


class ChatMessageResponse(BaseModel):
    id: UUID
    skill_id: UUID
    author_id: UUID
    author_name: str
    content: str
    created_at: datetime
    edited_at: Optional[datetime] = None


class ChatMessageEdit(BaseModel):
    content: str = Field(..., min_length=1, max_length=1000)


class ChatHistoryResponse(BaseModel):
    skill_id: UUID
    messages: List[ChatMessageResponse]
