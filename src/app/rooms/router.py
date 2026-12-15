import uuid

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette import status as ws_status

from app.auth.dependencies import get_current_user, get_websocket_user
from app.auth.models import User
from app.database import AsyncSessionLocal, get_db
from app.rooms.models import Room
from app.rooms.schemas import RoomCreate, RoomOut, WSEvent
from app.rooms.service import RoomService, manager

router = APIRouter(tags=["rooms"])


@router.post("/rooms", response_model=RoomOut, status_code=201)
async def create_room(
    data: RoomCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RoomOut:
    room = await RoomService(db).create_room(current_user.id, data)
    return RoomOut.model_validate(room)


@router.websocket("/ws/rooms/{room_id}")
async def room_websocket(websocket: WebSocket, room_id: uuid.UUID) -> None:
    async with AsyncSessionLocal() as db:
        user = await get_websocket_user(websocket, db)
        if user is None:
            await websocket.close(code=ws_status.WS_1008_POLICY_VIOLATION)
            return
        room = await db.get(Room, room_id)
        if room is None:
            await websocket.close(code=ws_status.WS_1008_POLICY_VIOLATION)
            return
        user_id = user.id

    await manager.connect(room_id, websocket)
    try:
        while True:
            raw = await websocket.receive_json()
            try:
                event = WSEvent.model_validate(raw)
            except ValidationError:
                await websocket.send_json(
                    {"action": "error", "data": {"detail": "Invalid event payload"}}
                )
                continue

            try:
                async with AsyncSessionLocal() as db:
                    result = await RoomService(db).dispatch(room_id, user_id, event)
            except HTTPException as exc:
                await websocket.send_json(
                    {"action": "error", "data": {"detail": exc.detail}}
                )
                continue
            except ValidationError:
                await websocket.send_json(
                    {"action": "error", "data": {"detail": "Invalid event payload"}}
                )
                continue

            await manager.broadcast(
                room_id, WSEvent(action=event.action, data=result)
            )
    except WebSocketDisconnect:
        pass
    finally:
        await manager.disconnect(room_id, websocket)
