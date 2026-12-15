import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user
from app.auth.models import User
from app.chat.schemas import ChatLogOut
from app.chat.service import ChatService
from app.database import get_db

router = APIRouter(tags=["chat"])


@router.get("/rooms/{room_id}/chat", response_model=list[ChatLogOut])
async def get_room_chat(
    room_id: uuid.UUID,
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ChatLogOut]:
    messages = await ChatService(db).get_room_history(room_id, limit=limit)
    return [ChatLogOut.model_validate(message) for message in messages]
