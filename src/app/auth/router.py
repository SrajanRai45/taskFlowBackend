from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.schemas import TokenResponse, UserLogin, UserOut, UserRegister
from app.auth.service import AuthService
from app.database import get_db

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def register(
    data: UserRegister, db: AsyncSession = Depends(get_db)
) -> UserOut:
    user = await AuthService(db).register_user(data)
    return UserOut.model_validate(user)


@router.post("/login", response_model=TokenResponse)
async def login(data: UserLogin, db: AsyncSession = Depends(get_db)) -> TokenResponse:
    user = await AuthService(db).authenticate_user(data)
    return TokenResponse(access_token=AuthService.create_access_token(user.id))
