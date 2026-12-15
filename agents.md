# TaskFlow Backend — Agent Session Memory

This file stores persistent session memories, decisions, and progress for building this project.
Read this first in any new session before making changes.

## Ground Rules

- **Authoritative spec:** `taskflow_specifications.md` in the repo root. Follow it strictly.
- **Scope rule from spec:** create only what is mentioned in the spec; do not add out-of-scope features.
- **Git:** The user handles all commits. Never run `git commit` unless explicitly asked.
- **Package manager:** `uv` with `pyproject.toml` / `uv.lock`. Do not use pip/requirements.txt.
- **Runtime/tooling facts:** Python 3.14.4 installed system-wide, uv 0.13.15.

## Project Summary

TaskFlow backend: asynchronous modular monolith built with FastAPI.

### Tech Stack

- FastAPI + uvicorn (async REST + persistent WebSockets)
- uv toolchain, `pyproject.toml`
- PostgreSQL via async SQLAlchemy + asyncpg
- JWT auth (PyJWT) with `Authorization: Bearer <token>`
- Password hashing: Argon2id via `pwdlib`
- Pydantic / pydantic-settings for schemas and config
- Celery + Redis broker for background report aggregation
- Docker + docker-compose (app, PostgreSQL, Celery broker)
- pytest + httpx.AsyncClient for async end-to-end tests

### Planned Directory Structure (from spec LLD 2.2)

```text
pyproject.toml
uv.lock
Dockerfile
docker-compose.yml
entrypoint.sh                 # starts Celery worker + Uvicorn
src/app/
  main.py                     # FastAPI app init + router registration
  config.py                   # BaseSettings: DB_URL, JWT_SECRET, CELERY_BROKER_URL, CRON_SECRET
  database.py                 # async engine + async_sessionmaker
  auth/    router.py service.py dependencies.py models.py schemas.py
  rooms/   router.py service.py models.py schemas.py   # service.py has RoomService + ConnectionManager
  tasks/   router.py service.py models.py schemas.py
  timers/  router.py service.py models.py schemas.py
  chat/    router.py service.py models.py schemas.py
  reports/ router.py service.py tasks.py models.py schemas.py
tests/e2e/                    # pytest async e2e tests
```

### Database Schema Summary

- `users`: id UUID PK, username VARCHAR(100) UNIQUE NOT NULL, email VARCHAR(255) UNIQUE NOT NULL indexed, hashed_password VARCHAR(255), created_at TIMESTAMPTZ default now()
- `rooms`: id UUID PK, name VARCHAR(120), owner_id FK users.id NOT NULL, is_active BOOLEAN default True, created_at TIMESTAMPTZ
- `tasks`: id UUID PK, user_id FK users.id NOT NULL indexed, room_id FK rooms.id NULLABLE indexed, name VARCHAR(200), desc TEXT NULLABLE, eisenhower_tag ENUM(DO_FIRST, SCHEDULE, DELEGATE, ELIMINATE) NOT NULL, is_completed BOOLEAN default False, created_at TIMESTAMPTZ
- `timer_logs`: id UUID PK, user_id FK indexed, task_id FK tasks.id NOT NULL indexed, room_id FK rooms.id NULLABLE, started_at TIMESTAMPTZ NOT NULL indexed, ended_at TIMESTAMPTZ NULLABLE (NULL while active), duration_seconds INTEGER default 0
- `chat_logs`: id UUID PK, room_id FK NOT NULL indexed, user_id FK NOT NULL, message TEXT NOT NULL, created_at TIMESTAMPTZ default now() indexed
- `student_reports`: id UUID PK, user_id FK NOT NULL indexed, report_type ENUM(DAILY, WEEKLY) NOT NULL, period_start DATE, period_end DATE, total_focus_seconds INTEGER default 0, tasks_completed INTEGER default 0, eisenhower_breakdown JSONB default {}, generated_at TIMESTAMPTZ default now(), UNIQUE(user_id, report_type, period_start)

### API & WebSocket Endpoints

| Protocol | Route | Auth | Description |
| :--- | :--- | :--- | :--- |
| POST | `/auth/register` | Public | Register user (Argon2id hash) |
| POST | `/auth/login` | Public | Authenticate and issue JWT |
| POST | `/rooms` | JWT Bearer | Create room, return room_id |
| WS | `/ws/rooms/{room_id}` | JWT token | Realtime task/timer/chat events |
| GET/POST | `/tasks` | JWT Bearer | List/create tasks with eisenhower_tag |
| PATCH/DELETE | `/tasks/{task_id}` | JWT Bearer | Update/delete task |
| POST | `/timers/start` | JWT Bearer | Start timer_log entry |
| POST | `/timers/{timer_id}/stop` | JWT Bearer | Stop timer, store duration_seconds |
| GET | `/rooms/{room_id}/chat` | JWT Bearer | Fetch room chat history |
| GET | `/reports` | JWT Bearer | Fetch stored daily/weekly reports |
| POST | `/internal/reports/trigger/{report_type}` | Cron secret header | Enqueue Celery report job |

### Service Contracts and WS Events

- AuthService: `hash_password`, `verify_password`, `create_access_token`, `decode_access_token`.
- RoomService + ConnectionManager: `create_room`, `connect`, `disconnect`, `broadcast`. WS actions: `task.create`, `task.update`, `timer.start`, `timer.stop`, `chat.send`; persist then broadcast.
- TasksService: create/list/update/delete; list filters by `room_id`, `eisenhower_tag`; user-scoped ownership.
- TimerService: `start_timer` (ended_at NULL) / `stop_timer` (compute duration_seconds).
- ChatService: `save_message`, `get_room_history(limit=50)`.
- Reports: Celery tasks `generate_daily_report` / `generate_weekly_report` aggregate `timer_logs` + `tasks` and upsert `student_reports`; `get_user_reports(user_id, report_type)` reads them.

## Decisions Log

- JWT library: PyJWT (modern standard, "the normal way").
- Celery broker: Redis (`CELERY_BROKER_URL`).
- Source package will live under `src/app`; tests under `tests/e2e`.
- `pwdlib[argon2]` provides Argon2id hashing.
- Added `email-validator` for Pydantic email validation if using `EmailStr`.
- Added `.gitignore` so `.venv/` and caches are not committed.

## Progress Log

- [x] Created `agents.md` memory file.
- [x] Created `pyproject.toml` (runtime + dev dependencies) and ran `uv sync` to generate `uv.lock`.
  - `uv sync` selected CPython 3.12.15 for `.venv`, resolved 58 packages, installed 56.
  - Key resolved versions: fastapi 0.168.1, uvicorn 0.57.0, sqlalchemy 2.1.10, asyncpg 0.32.0, pydantic 2.14.4, pydantic-settings 2.16.4, pwdlib 0.4.2, pyjwt 2.15.1, celery 5.7.0, redis 8.2.1, pytest 9.2.0, pytest-asyncio 1.5.0, httpx 0.29.0.
  - Project installed in editable mode via hatchling (`taskflow-backend`), so imports use `app.*` from `src/app` once created.
  - Note: SQLAlchemy resolved to 2.1.x, pytest to 9.x (newer than spec-era versions); keep compatibility in mind.
  - User will make the first commit.

## Next Steps (pending)

1. Implement directory skeleton and config/database modules.
2. Implement auth module + dependency guard.
3. Implement rooms, tasks, timers, chat modules and WebSocket dispatch.
4. Implement reports module + Celery tasks + trigger endpoint with cron secret.
5. Add Dockerfile, entrypoint.sh, docker-compose.yml.
6. Add pytest e2e tests against PostgreSQL and verify.
