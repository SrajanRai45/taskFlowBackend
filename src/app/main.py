from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

from fastapi import FastAPI

from app.auth import models as _auth_models  # noqa: F401
from app.auth.router import router as auth_router
from app.chat import models as _chat_models  # noqa: F401
from app.chat.router import router as chat_router
from app.database import Base, engine
from app.reports import models as _report_models  # noqa: F401
from app.reports.router import router as reports_router
from app.rooms import models as _room_models  # noqa: F401
from app.rooms.router import router as rooms_router
from app.tasks import models as _task_models  # noqa: F401
from app.tasks.router import router as tasks_router
from app.timers import models as _timer_models  # noqa: F401
from app.timers.router import router as timers_router


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    yield
    await engine.dispose()


app = FastAPI(title="TaskFlow Backend", version="0.1.0", lifespan=lifespan)

app.include_router(auth_router)
app.include_router(rooms_router)
app.include_router(tasks_router)
app.include_router(timers_router)
app.include_router(chat_router)
app.include_router(reports_router)
