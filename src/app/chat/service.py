import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.chat.models import ChatLog
from app.rooms.models import Room


class ChatService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def save_message(
        self, room_id: uuid.UUID, user_id: uuid.UUID, message: str
    ) -> ChatLog:
        room = await self.db.get(Room, room_id)
        if room is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Room not found"
            )
        chat_log = ChatLog(room_id=room_id, user_id=user_id, message=message)
        self.db.add(chat_log)
        await self.db.commit()
        await self.db.refresh(chat_log)
        return chat_log

    async def get_room_history(
        self, room_id: uuid.UUID, limit: int = 50
    ) -> list[ChatLog]:
        room = await self.db.get(Room, room_id)
        if room is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Room not found"
            )
        stmt = (
            select(ChatLog)
            .where(ChatLog.room_id == room_id)
            .order_by(ChatLog.created_at.desc())
            .limit(limit)
        )
        result = await self.db.execute(stmt)
        return list(reversed(result.scalars().all()))
