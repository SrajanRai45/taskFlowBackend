import uuid
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import HTTPException, status
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import User
from app.auth.schemas import UserLogin, UserRegister
from app.config import settings

JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24

password_hash = PasswordHash((Argon2Hasher(),))


class AuthService:
    def __init__(self, db: AsyncSession | None = None) -> None:
        self.db = db

    @staticmethod
    def hash_password(plain: str) -> str:
        return password_hash.hash(plain)

    @staticmethod
    def verify_password(plain: str, hashed: str) -> bool:
        try:
            return password_hash.verify(plain, hashed)
        except Exception:
            return False

    @staticmethod
    def create_access_token(user_id: uuid.UUID) -> str:
        expire = datetime.now(timezone.utc) + timedelta(
            minutes=ACCESS_TOKEN_EXPIRE_MINUTES
        )
        payload = {"sub": str(user_id), "exp": expire}
        return jwt.encode(payload, settings.JWT_SECRET, algorithm=JWT_ALGORITHM)

    @staticmethod
    def decode_access_token(token: str) -> uuid.UUID:
        credentials_error = HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )
        try:
            payload = jwt.decode(
                token, settings.JWT_SECRET, algorithms=[JWT_ALGORITHM]
            )
            subject = payload.get("sub")
            if not subject:
                raise credentials_error
            return uuid.UUID(str(subject))
        except HTTPException:
            raise
        except (jwt.PyJWTError, ValueError, TypeError) as exc:
            raise credentials_error from exc

    async def register_user(self, data: UserRegister) -> User:
        if self.db is None:
            raise RuntimeError("Database session is required")
        existing = await self.db.execute(
            select(User).where(
                or_(User.username == data.username, User.email == str(data.email))
            )
        )
        if existing.scalars().first() is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Username or email already registered",
            )
        user = User(
            username=data.username,
            email=str(data.email),
            hashed_password=self.hash_password(data.password),
        )
        self.db.add(user)
        await self.db.commit()
        await self.db.refresh(user)
        return user

    async def authenticate_user(self, data: UserLogin) -> User:
        if self.db is None:
            raise RuntimeError("Database session is required")
        result = await self.db.execute(
            select(User).where(
                or_(User.username == data.username, User.email == data.username)
            )
        )
        user = result.scalar_one_or_none()
        if user is None or not self.verify_password(
            data.password, user.hashed_password
        ):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid credentials",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return user
