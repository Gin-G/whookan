from pydantic import BaseModel, ConfigDict, StringConstraints
from typing import Annotated, Optional
from uuid import UUID


class SkillBase(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    description: Optional[str] = None


class SkillCreate(SkillBase):
    pass


class SkillUpdate(SkillBase):
    pass


class SkillInDB(SkillBase):
    id: UUID

    model_config = ConfigDict(from_attributes=True)


class Skill(SkillInDB):
    pass


class BulkSkillImport(BaseModel):
    skills: str  # Raw string containing skills (CSV or newline-separated)
    format: str = "newline"  # "newline" or "csv"
