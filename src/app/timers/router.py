import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user
from app.auth.models import User
from app.database import get_db
from app.timers.schemas import TimerLogOut, TimerStart
from app.timers.service import TimerService

router = APIRouter(tags=["timers"])


@router.get("/timers/logs", response_model=list[TimerLogOut])
async def list_timer_logs(
    room_id: uuid.UUID | None = Query(default=None),
    task_id: uuid.UUID | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[TimerLogOut]:
    timers = await TimerService(db).list_logs(
        current_user.id, room_id=room_id, task_id=task_id
    )
    return [TimerLogOut.model_validate(timer) for timer in timers]


@router.post("/timers/start", response_model=TimerLogOut, status_code=status.HTTP_201_CREATED)
async def start_timer(
    data: TimerStart,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TimerLogOut:
    timer = await TimerService(db).start_timer(
        current_user.id, data.task_id, data.room_id
    )
    return TimerLogOut.model_validate(timer)


@router.post("/timers/{timer_id}/stop", response_model=TimerLogOut)
async def stop_timer(
    timer_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TimerLogOut:
    timer = await TimerService(db).stop_timer(timer_id, current_user.id)
    return TimerLogOut.model_validate(timer)
