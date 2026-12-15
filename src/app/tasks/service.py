import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.rooms.models import Room
from app.tasks.models import EisenhowerTag, Task
from app.tasks.schemas import TaskCreate, TaskUpdate


class TasksService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def _ensure_room_exists(self, room_id: uuid.UUID | None) -> None:
        if room_id is None:
            return
        room = await self.db.get(Room, room_id)
        if room is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Room not found"
            )

    async def _get_owned_task(self, task_id: uuid.UUID, user_id: uuid.UUID) -> Task:
        task = await self.db.get(Task, task_id)
        if task is None or task.user_id != user_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Task not found"
            )
        return task

    async def create_task(self, user_id: uuid.UUID, data: TaskCreate) -> Task:
        await self._ensure_room_exists(data.room_id)
        task = Task(
            user_id=user_id,
            room_id=data.room_id,
            name=data.name,
            desc=data.desc,
            eisenhower_tag=data.eisenhower_tag,
            is_completed=data.is_completed,
        )
        self.db.add(task)
        await self.db.commit()
        await self.db.refresh(task)
        return task

    async def list_tasks(
        self,
        user_id: uuid.UUID,
        room_id: uuid.UUID | None = None,
        eisenhower_tag: str | None = None,
    ) -> list[Task]:
        stmt = select(Task).where(Task.user_id == user_id)
        if room_id is not None:
            stmt = stmt.where(Task.room_id == room_id)
        if eisenhower_tag is not None:
            stmt = stmt.where(Task.eisenhower_tag == eisenhower_tag)
        stmt = stmt.order_by(Task.created_at.desc())
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def update_task(
        self, task_id: uuid.UUID, user_id: uuid.UUID, data: TaskUpdate
    ) -> Task:
        task = await self._get_owned_task(task_id, user_id)
        updates = data.model_dump(exclude_unset=True)
        if "room_id" in updates:
            await self._ensure_room_exists(updates["room_id"])
        for field, value in updates.items():
            if field in {"name", "eisenhower_tag", "is_completed"} and value is None:
                continue
            setattr(task, field, value)
        await self.db.commit()
        await self.db.refresh(task)
        return task

    async def delete_task(self, task_id: uuid.UUID, user_id: uuid.UUID) -> None:
        task = await self._get_owned_task(task_id, user_id)
        await self.db.delete(task)
        await self.db.commit()
