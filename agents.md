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

## Implementation Details & Decisions (post-build memory)

- **Config env vars:** `DATABASE_URL`, `JWT_SECRET`, `CELERY_BROKER_URL`, `CRON_SECRET` (all have local dev defaults; JWT secret default is >=32 bytes to avoid PyJWT warnings). Note: original spec text said `DB_URL`, but deploy instructions require `DATABASE_URL`; code, compose, tests, and `.env` all use `DATABASE_URL` now.
- **DB session:** async engine + `AsyncSessionLocal` in `database.py`; `lifespan` in `main.py` runs `Base.metadata.create_all` (no migrations/Alembic, per spec).
- **Auth:** `POST /auth/register` returns user (no password hash); duplicate username/email -> 409. `POST /auth/login` accepts `username` or `email` in the `username` field with `password`, returns `{access_token, token_type: "bearer"}`. JWT HS256, 24h expiry. REST guard via HTTPBearer; WS token via `?token=` query param or `Authorization: Bearer`.
- **Services:** instantiated with `db` session (`TasksService(db)`, etc.). `ConnectionManager` + module-level `manager` in `rooms/service.py`; `RoomService.dispatch` handles WS actions.
- **WebSocket wire format:** client sends `{"action": "<task.create|task.update|timer.start|timer.stop|chat.send>", "data": {...}}`; server broadcasts `{"action": same, "data": <persisted model JSON>}` to all room connections including sender. Errors go only to sender as `{"action": "error", "data": {"detail": ...}}`. `task.create`/`timer.start` force `room_id` to the WS room; `task.update`/`timer.stop` require `task_id`/`timer_id` inside `data`.
- **Tasks:** enum `EisenhowerTag`; `GET /tasks` supports `room_id` and `eisenhower_tag` filters; CRUD scoped to owner (404 if not owned); PATCH uses `exclude_unset`. Deleting task with timer logs would hit FK constraint (no cascade defined).
- **Timers:** `GET /timers/logs` supports optional `room_id`/`task_id` filters, newest first. Start creates 201 row with `ended_at=None`; stop computes `duration_seconds`; stopping twice -> 400.
- **Chat:** `GET /rooms/{room_id}/chat` optional `limit` (1..200, default 50), returned in chronological order; 404 if room missing.
- **Reports:**
  - Periods (UTC): DAILY = today..today; WEEKLY = current ISO week Monday..Sunday.
  - `total_focus_seconds` = sum `timer_logs.duration_seconds` for timers with `started_at` in period.
  - `tasks_completed` = completed tasks with `created_at` in period; `eisenhower_breakdown` = counts of **all** tasks created in period by tag (all 4 keys always present, zeros included).
  - Aggregation upserts per user via PostgreSQL `ON CONFLICT (user_id, report_type, period_start) DO UPDATE`.
  - Celery tasks `reports.generate_daily_report` / `reports.generate_weekly_report` use a fresh async engine per run with `asyncio.run`.
  - Cron trigger header: `X-Cron-Secret`; invalid/missing -> 401; invalid report type -> 400; success -> 202 `{status: "queued", report_type, task_id}`. `GET /reports` requires JWT and accepts optional `report_type` (DAILY/WEEKLY, case-insensitive).
- **Docker:** `Dockerfile` uses `python:3.12-slim` + copied `uv` binary `ghcr.io/astral-sh/uv:0.13.15`, `uv sync --frozen --no-dev`. `entrypoint.sh` starts Celery worker in background with `--pool=solo` (low memory for Render Free) + `exec uvicorn` on `${PORT:-8000}` (Render sets `PORT`). Compose services: `db` (postgres:16-alpine), `redis` (redis:7-alpine), `app`. Default dev secrets in compose are >=32 bytes for JWT.
- **Tests:** `pytest` config sets `asyncio_mode="auto"` and session loop scopes. `tests/e2e/conftest.py` sets test env before app import, creates `taskflow_test` DB via asyncpg, drops/creates tables, launches a real Celery worker subprocess (`--pool=solo`) and in-process Uvicorn server on a free port; tests use `httpx.AsyncClient` + `websockets` client. Requires Postgres/Redis on localhost:5432/6379 (`docker compose up -d db redis`). `websockets` added to dev dependency group.
- **Resolved versions note:** SQLAlchemy 2.1.10, pytest 9.2.0, FastAPI 0.168.1, Starlette 1.10.0, Celery 5.7.0, pydantic 2.14.4.

## Progress Log

- [x] Created `agents.md` memory file.
- [x] Created `pyproject.toml` (runtime + dev dependencies) and ran `uv sync` to generate `uv.lock`.
  - `uv sync` selected CPython 3.12.15 for `.venv`, resolved 58 packages, installed 56. Later added `websockets` to dev group (still 58 resolved packages).
  - Project installed in editable mode via hatchling (`taskflow-backend`), so imports use `app.*` from `src/app`.
  - User made initial commit and switched to `dev` branch before development started.
- [x] Implemented full modular monolith: `config.py`, `database.py`, `main.py`, and `auth/ rooms/ tasks/ timers/ chat/ reports/` modules per spec LLD (including `__init__.py` files).
- [x] Added `Dockerfile`, `entrypoint.sh` (executable), `docker-compose.yml`.
- [x] Added e2e tests in `tests/e2e/`: `conftest.py`, `test_auth.py`, `test_tasks_rooms.py`, `test_websocket.py`, `test_timers_reports.py`.
- [x] Verified `docker compose config`, `docker compose build app`, full stack smoke (register 201 via compose app), and `pytest -q` -> **5 passed** (no warnings after lengthening test/default JWT secret).
- [x] Stop compose services after testing (`docker compose down`) to leave clean environment.
- [x] Deploy-readiness cleanup: removed stray Node/Neon files (`neon.ts`, `package.json`, `package-lock.json`, `.env.local`, `.neon`, `node_modules/`); renamed env var `DB_URL` -> `DATABASE_URL` across code/compose/tests/`.env`; switched Celery entrypoint to `--pool=solo` for Render Free; updated `.gitignore`. Re-verified `pytest -q` (5 passed), app `SELECT 1` against Neon, Docker build + compose smoke register 201, then stopped compose.

## Neon Setup & Secrets (memory)

- Neon CLI installed globally via npm: `neon@latest` (v9.16.2). CLI profile `DEFAULT` authenticated via OAuth (account `74dc019b-90e1-4fbe-a2ce-2dfbcf49505c`).
- Linked existing Neon project via `neon init -y --agent opencode --org-id org-young-bar-15288734 --project-id orange-fire-55465495`.
  - Project: `taskFlow-db` (`orange-fire-55465495`)
  - Org: `org-young-bar-15288734`
  - Production branch: `production` (`br-curly-recipe-awg2ym0h`)
  - Console: https://console.neon.tech/app/projects/orange-fire-55465495/
- Neon init had generated `neon.ts`, `package.json`, `package-lock.json`, `.env.local`, `.neon`, `node_modules/`; per `newInstructions.txt` cleanup these stray Node/Neon files were removed so repo stays strictly Python (`uv` + `pyproject.toml`). Neon skills/MCP user-level config remains installed (`/home/srajan/.config/opencode/opencode.jsonc`, URL `https://mcp.neon.tech/mcp`). Minted MCP API key was not stored in repo.
- Created `.env` (ignored, mode 600) with app-required keys:
  - `DATABASE_URL` (renamed from `DB_URL` for Render alignment): derived from Neon pooled `DATABASE_URL`; scheme `postgresql+asyncpg://`, query converted from `sslmode`/`channel_binding` to `?ssl=require` because asyncpg rejects `channel_binding`. Verified `SELECT 1` against Neon succeeds.
  - `JWT_SECRET`: generated random (64 chars).
  - `CRON_SECRET`: generated random (43 chars).
  - `CELERY_BROKER_URL`: currently `redis://localhost:6379/0` locally; on Render must be set to Upstash Redis TLS URL `rediss://default:<token>@<endpoint>.upstash.io:6379?ssl_cert_reqs=required` (or `CERT_NONE`; Celery accepts both strings for backend; `required` preferred). Never commit `.env`.
- NEVER print or commit secret values from `.env` / `.env.local`.
- Our app config expects exactly `DATABASE_URL`, `JWT_SECRET`, `CELERY_BROKER_URL`, `CRON_SECRET`.

## Render Deploy Notes (memory)

- Render Web Service (Docker runtime, branch `main`, Free, region Virginia/US East) env vars to add in Dashboard -> Environment:
  - `DATABASE_URL` = Neon asyncpg URL with `?ssl=require` (from local `.env`)
  - `CELERY_BROKER_URL` = Upstash Redis TLS URL (`rediss://...`)
  - `JWT_SECRET` = local `.env` value or new random 32+ chars
  - `CRON_SECRET` = local `.env` value or new random 32+ chars
- App does not read `CORS_ORIGINS` currently (not in spec); only the four vars above are required.
- QStash schedules: POST `https://<render-service>/internal/reports/trigger/daily` cron `5 0 * * *`, and `/weekly` cron `15 0 * * 1`, both with header `x-cron-secret: <CRON_SECRET>`.
- User handles git commit/merge `dev` -> `main`/push and Render/Upstash dashboards; agent only made code deploy-ready. Current branch is `dev`.

## Next Steps (pending)

- User: review/commit cleanup + rename changes on `dev` (user handles all commits), merge into `main`, push, create Upstash Redis + Render Web Service, set the 4 env vars above, configure QStash schedules.
- Restart opencode agent once if Neon MCP server not loaded.
- If further changes requested locally: start local Postgres/Redis with `docker compose up -d db redis` before `uv run pytest`. For production data use Neon credentials from `.env`.
