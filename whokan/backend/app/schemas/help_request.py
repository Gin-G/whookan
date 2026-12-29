from pydantic import BaseModel, Field, validator
from typing import Optional
from uuid import UUID
from datetime import datetime


class HelpRequestBase(BaseModel):
    skill_id: UUID
    description: str = Field(..., min_length=1, max_length=2000)


class HelpRequestCreate(HelpRequestBase):
    # Either the ID or the name; a name nobody has listed yet is fine
    skill_id: Optional[UUID] = None
    skill_name: str = Field("", max_length=100)
    addressed_to_id: Optional[UUID] = None

    @validator("skill_name", always=True)
    def skill_is_given(cls, v: str, values: dict) -> str:
        if not v.strip() and not values.get("skill_id"):
            raise ValueError("Please name a skill")
        return v.strip()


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
