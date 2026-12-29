from pydantic import BaseModel, ConfigDict, Field, model_validator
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

    @model_validator(mode="after")
    def skill_is_given(self) -> "HelpRequestCreate":
        self.skill_name = self.skill_name.strip()
        if not self.skill_name and not self.skill_id:
            raise ValueError("Please name a skill")
        return self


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

    model_config = ConfigDict(from_attributes=True)


class HelpRequest(HelpRequestInDB):
    pass
