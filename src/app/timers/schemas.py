import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class TimerStart(BaseModel):
    task_id: uuid.UUID
    room_id: uuid.UUID | None = None


class TimerLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    task_id: uuid.UUID
    room_id: uuid.UUID | None
    started_at: datetime
    ended_at: datetime | None
    duration_seconds: int
