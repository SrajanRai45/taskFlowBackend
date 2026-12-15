import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.tasks.models import EisenhowerTag


class TaskCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    desc: str | None = None
    eisenhower_tag: EisenhowerTag
    room_id: uuid.UUID | None = None
    is_completed: bool = False


class TaskUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    desc: str | None = None
    eisenhower_tag: EisenhowerTag | None = None
    room_id: uuid.UUID | None = None
    is_completed: bool | None = None


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    room_id: uuid.UUID | None
    name: str
    desc: str | None
    eisenhower_tag: EisenhowerTag
    is_completed: bool
    created_at: datetime
