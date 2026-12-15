from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.websockets import WebSocket

from app.auth.models import User
from app.auth.service import AuthService
from app.database import get_db

bearer_scheme = HTTPBearer(auto_error=False)


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _unauthorized()
    user_id = AuthService.decode_access_token(credentials.credentials)
    user = await db.get(User, user_id)
    if user is None:
        raise _unauthorized()
    return user


async def get_user_from_token(token: str | None, db: AsyncSession) -> User | None:
    if not token:
        return None
    try:
        user_id = AuthService.decode_access_token(token)
    except HTTPException:
        return None
    return await db.get(User, user_id)


async def get_websocket_user(websocket: WebSocket, db: AsyncSession) -> User | None:
    token = websocket.query_params.get("token")
    if not token:
        authorization = websocket.headers.get("authorization", "")
        if authorization.lower().startswith("bearer "):
            token = authorization[7:].strip()
    return await get_user_from_token(token, db)
