import uuid
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.rooms.models import Room
from app.tasks.models import Task
from app.timers.models import TimerLog


class TimerService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def start_timer(
        self, user_id: uuid.UUID, task_id: uuid.UUID, room_id: uuid.UUID | None
    ) -> TimerLog:
        task = await self.db.get(Task, task_id)
        if task is None or task.user_id != user_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Task not found"
            )
        if room_id is not None:
            room = await self.db.get(Room, room_id)
            if room is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND, detail="Room not found"
                )
        timer = TimerLog(
            user_id=user_id,
            task_id=task_id,
            room_id=room_id,
            started_at=datetime.now(timezone.utc),
            ended_at=None,
            duration_seconds=0,
        )
        self.db.add(timer)
        await self.db.commit()
        await self.db.refresh(timer)
        return timer

    async def stop_timer(self, timer_id: uuid.UUID, user_id: uuid.UUID) -> TimerLog:
        timer = await self.db.get(TimerLog, timer_id)
        if timer is None or timer.user_id != user_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Timer not found"
            )
        if timer.ended_at is not None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Timer already stopped",
            )
        ended_at = datetime.now(timezone.utc)
        timer.ended_at = ended_at
        timer.duration_seconds = max(
            0, int((ended_at - timer.started_at).total_seconds())
        )
        await self.db.commit()
        await self.db.refresh(timer)
        return timer

    async def list_logs(
        self,
        user_id: uuid.UUID,
        room_id: uuid.UUID | None = None,
        task_id: uuid.UUID | None = None,
    ) -> list[TimerLog]:
        stmt = select(TimerLog).where(TimerLog.user_id == user_id)
        if room_id is not None:
            stmt = stmt.where(TimerLog.room_id == room_id)
        if task_id is not None:
            stmt = stmt.where(TimerLog.task_id == task_id)
        stmt = stmt.order_by(TimerLog.started_at.desc())
        result = await self.db.execute(stmt)
        return list(result.scalars().all())
