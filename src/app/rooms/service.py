import uuid
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.websockets import WebSocket

from app.chat.schemas import ChatLogOut, ChatMessageCreate
from app.chat.service import ChatService
from app.rooms.models import Room
from app.rooms.schemas import RoomCreate, WSEvent
from app.tasks.schemas import TaskCreate, TaskOut, TaskUpdate
from app.tasks.service import TasksService
from app.timers.schemas import TimerLogOut, TimerStart
from app.timers.service import TimerService


class ConnectionManager:
    def __init__(self) -> None:
        self._connections: dict[uuid.UUID, set[WebSocket]] = {}

    async def connect(self, room_id: uuid.UUID, websocket: WebSocket) -> None:
        await websocket.accept()
        self._connections.setdefault(room_id, set()).add(websocket)

    async def disconnect(self, room_id: uuid.UUID, websocket: WebSocket) -> None:
        connections = self._connections.get(room_id)
        if connections is None:
            return
        connections.discard(websocket)
        if not connections:
            self._connections.pop(room_id, None)

    async def broadcast(self, room_id: uuid.UUID, event: WSEvent) -> None:
        payload = event.model_dump(mode="json")
        stale: list[WebSocket] = []
        for websocket in list(self._connections.get(room_id, set())):
            try:
                await websocket.send_json(payload)
            except Exception:
                stale.append(websocket)
        for websocket in stale:
            await self.disconnect(room_id, websocket)


manager = ConnectionManager()


def _parse_uuid(value: Any, field_name: str) -> uuid.UUID:
    if value is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{field_name} is required",
        )
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid {field_name}",
        ) from exc


class RoomService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def create_room(self, owner_id: uuid.UUID, data: RoomCreate) -> Room:
        room = Room(name=data.name, owner_id=owner_id)
        self.db.add(room)
        await self.db.commit()
        await self.db.refresh(room)
        return room

    async def dispatch(
        self, room_id: uuid.UUID, user_id: uuid.UUID, event: WSEvent
    ) -> dict[str, Any]:
        action = event.action
        data = event.data

        if action == "task.create":
            payload = {**data, "room_id": room_id}
            task = await TasksService(self.db).create_task(
                user_id, TaskCreate.model_validate(payload)
            )
            return TaskOut.model_validate(task).model_dump(mode="json")

        if action == "task.update":
            task_id = _parse_uuid(data.get("task_id"), "task_id")
            update_data = {key: value for key, value in data.items() if key != "task_id"}
            task = await TasksService(self.db).update_task(
                task_id, user_id, TaskUpdate.model_validate(update_data)
            )
            return TaskOut.model_validate(task).model_dump(mode="json")

        if action == "timer.start":
            payload = {**data, "room_id": room_id}
            schema = TimerStart.model_validate(payload)
            timer = await TimerService(self.db).start_timer(
                user_id, schema.task_id, schema.room_id
            )
            return TimerLogOut.model_validate(timer).model_dump(mode="json")

        if action == "timer.stop":
            timer_id = _parse_uuid(data.get("timer_id"), "timer_id")
            timer = await TimerService(self.db).stop_timer(timer_id, user_id)
            return TimerLogOut.model_validate(timer).model_dump(mode="json")

        if action == "chat.send":
            schema = ChatMessageCreate.model_validate(data)
            chat_log = await ChatService(self.db).save_message(
                room_id, user_id, schema.message
            )
            return ChatLogOut.model_validate(chat_log).model_dump(mode="json")

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown WebSocket action: {action}",
        )
