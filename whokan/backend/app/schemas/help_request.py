from pydantic import BaseModel, Field
from typing import Optional
from uuid import UUID
from datetime import datetime


class HelpRequestBase(BaseModel):
    skill_id: UUID
    description: str = Field(..., min_length=1, max_length=2000)


class HelpRequestCreate(HelpRequestBase):
    addressed_to_id: Optional[UUID] = None


class HelpRequestInDB(HelpRequestBase):
    id: UUID
    requester_id: UUID
    addressed_to_id: Optional[UUID] = None
    helper_id: Optional[UUID] = None
    created_at: datetime = Field(default_factory=datetime.now)
    status: str = "open"  # open, in_progress, completed, cancelled
    requester_name: str = ""
    addressed_to_name: str = ""
    helper_name: str = ""
    skill_name: str = ""

    class Config:
        orm_mode = True


class HelpRequest(HelpRequestInDB):
    pass
