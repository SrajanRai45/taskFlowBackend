# TaskFlow Backend

Asynchronous **FastAPI** backend for TaskFlow — a collaborative study workspace with authentication, multi-user rooms with real-time WebSocket sync, Eisenhower-prioritized tasks, focus timers, room chat, and scheduled daily/weekly study reports.

Built as an **asynchronous modular monolith** backed by PostgreSQL, with Celery handling background report aggregation.

---

## Features

- **Authentication** — user registration and login with Argon2id password hashing (`pwdlib`) and JWT bearer tokens (`PyJWT`).
- **Rooms & real-time sync** — create rooms and connect over WebSockets; task, timer, and chat events are persisted and broadcast to all connected room participants.
- **Tasks** — async CRUD with Eisenhower tags (`DO_FIRST`, `SCHEDULE`, `DELEGATE`, `ELIMINATE`), optional room association, and owner-scoped access.
- **Focus timers** — start/stop timer logs with computed `duration_seconds`, plus a logs endpoint.
- **Chat** — persist room messages and retrieve room chat history.
- **Reports** — Celery background jobs aggregate focus time and task metrics per user into `student_reports`; exposed via a JWT-guarded reports endpoint and triggered by a secret-protected cron webhook.
- **Containerized** — single container runs both the Uvicorn ASGI server and Celery worker; Docker Compose provides app + PostgreSQL + Redis locally.

---

## Tech Stack

| Area | Technology |
| :--- | :--- |
| Web framework | FastAPI + Uvicorn (`uvicorn[standard]`) |
| Packaging / tooling | `uv` + `pyproject.toml` + `uv.lock` |
| Database | PostgreSQL (async via `asyncpg` + SQLAlchemy asyncio) |
| Validation / config | Pydantic v2 + `pydantic-settings` |
| Auth | PyJWT (HS256) + `pwdlib` Argon2id |
| Background jobs | Celery + Redis broker |
| Containerization | Docker + Docker Compose |
| Tests | pytest + pytest-asyncio + httpx + websockets |

Requires **Python 3.12+** (virtual env managed by `uv`) and **Docker / Docker Compose** for local PostgreSQL + Redis.

---

## Project Structure

```text
.
├── Dockerfile
├── docker-compose.yml
├── entrypoint.sh                 # Starts Celery worker + Uvicorn
├── pyproject.toml
├── uv.lock
├── src/
│   └── app/
│       ├── main.py                # FastAPI app init, lifespan, router registration
│       ├── config.py              # Pydantic settings
│       ├── database.py            # Async engine, session factory, Base
│       ├── auth/
│       │   ├── router.py          # POST /auth/register, POST /auth/login
│       │   ├── service.py         # Hashing, JWT encode/decode, register/login
│       │   ├── dependencies.py    # REST + WebSocket auth guards
│       │   ├── models.py          # User
│       │   └── schemas.py
│       ├── rooms/
│       │   ├── router.py          # POST /rooms, WS /ws/rooms/{room_id}
│       │   ├── service.py         # RoomService + ConnectionManager + WS dispatch
│       │   ├── models.py          # Room
│       │   └── schemas.py
│       ├── tasks/
│       │   ├── router.py          # /tasks CRUD
│       │   ├── service.py         # TasksService
│       │   ├── models.py          # Task + EisenhowerTag
│       │   └── schemas.py
│       ├── timers/
│       │   ├── router.py          # /timers/start, /timers/{id}/stop, /timers/logs
│       │   ├── service.py         # TimerService
│       │   ├── models.py          # TimerLog
│       │   └── schemas.py
│       ├── chat/
│       │   ├── router.py          # GET /rooms/{room_id}/chat
│       │   ├── service.py         # ChatService
│       │   ├── models.py          # ChatLog
│       │   └── schemas.py
│       └── reports/
│           ├── router.py          # GET /reports, POST /internal/reports/trigger/{type}
│           ├── service.py         # ReportService
│           ├── tasks.py           # Celery app + daily/weekly aggregation
│           ├── models.py          # StudentReport + ReportType
│           └── schemas.py
└── tests/
    └── e2e/                       # Async end-to-end tests
```

---

## Getting Started

### 1. Environment Variables

Create a `.env` file in the repository root (it is gitignored; never commit secrets):

```dotenv
DATABASE_URL=postgresql+asyncpg://taskflow:taskflow@localhost:5432/taskflow
JWT_SECRET=replace-with-a-random-secret-at-least-32-characters
CELERY_BROKER_URL=redis://localhost:6379/0
CRON_SECRET=replace-with-a-second-random-secret
```

| Variable | Description | Local default |
| :--- | :--- | :--- |
| `DATABASE_URL` | Async SQLAlchemy PostgreSQL URL. Must use the `postgresql+asyncpg://` driver scheme. | `postgresql+asyncpg://taskflow:taskflow@localhost:5432/taskflow` |
| `JWT_SECRET` | Secret used to sign/verify JWT access tokens. Use 32+ random characters in production. | dev placeholder |
| `CELERY_BROKER_URL` | Redis broker URL for Celery. | `redis://localhost:6379/0` |
| `CRON_SECRET` | Shared secret required in the `X-Cron-Secret` header for report trigger requests. | dev placeholder |

Generate production secrets with:

```bash
openssl rand -hex 32
```

> **Using Neon PostgreSQL?** Convert the connection string prefix to `postgresql+asyncpg://` and replace `?sslmode=require` (and remove `channel_binding`) with `?ssl=require`, since `asyncpg` uses `ssl=require`. Example shape: `postgresql+asyncpg://user:password@host/dbname?ssl=require`.
>
> **Using Upstash Redis on Render?** Use the TLS URL and append the Celery SSL parameter: `rediss://default:<token>@<endpoint>.upstash.io:6379?ssl_cert_reqs=required`.

### 2. Run Locally

#### Option A — Full Docker Compose stack

Starts PostgreSQL, Redis, and the app container (which runs Uvicorn + Celery worker):

```bash
docker compose up --build
```

The API is available at `http://localhost:8000` (interactive FastAPI docs at `http://localhost:8000/docs`). Stop with `docker compose down`.

#### Option B — Local Python process

Start PostgreSQL and Redis with Docker, then run the API and worker with `uv`:

```bash
# 1. Install dependencies
uv sync

# 2. Start local Postgres + Redis
docker compose up -d --wait db redis

# 3. Run the FastAPI server
uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# 4. In a second terminal, run the Celery worker
uv run celery -A app.reports.tasks.celery_app worker --loglevel=info --pool=solo
```

Database tables are created automatically from the SQLAlchemy models on application startup via `Base.metadata.create_all` (there is no separate migration tool in this project).

---

## API Reference

All protected REST endpoints require a JWT header:

```http
Authorization: Bearer <access_token>
```

### Auth

| Method | Route | Auth | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/auth/register` | Public | Register a user. Body: `{ "username", "email", "password" }` (password min 8 chars). Returns the created user (`201`). Duplicate username/email returns `409`. |
| `POST` | `/auth/login` | Public | Login with `{ "username", "password" }` — `username` may be either the username or email. Returns `{ "access_token", "token_type": "bearer" }`. |

### Rooms

| Method | Route | Auth | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/rooms` | JWT Bearer | Create a room. Body: `{ "name" }`. Returns room including `id` (`201`). |
| `WS` | `/ws/rooms/{room_id}` | JWT token via `?token=<JWT>` query param or `Authorization: Bearer` header | Persistent bidirectional WebSocket for room events. |

### Tasks

| Method | Route | Auth | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/tasks` | JWT Bearer | List the current user's tasks. Optional query filters: `room_id`, `eisenhower_tag`. |
| `POST` | `/tasks` | JWT Bearer | Create a task. Body: `{ "name", "desc"?, "eisenhower_tag", "room_id"?, "is_completed"? }`. Returns task (`201`). |
| `PATCH` | `/tasks/{task_id}` | JWT Bearer | Update fields of an owned task. |
| `DELETE` | `/tasks/{task_id}` | JWT Bearer | Delete an owned task (`204`). |

`eisenhower_tag` must be one of: `DO_FIRST`, `SCHEDULE`, `DELEGATE`, `ELIMINATE`.

### Timers

| Method | Route | Auth | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/timers/start` | JWT Bearer | Start a timer for an owned task. Body: `{ "task_id", "room_id"? }`. Returns timer log (`201`) with `ended_at: null`. |
| `POST` | `/timers/{timer_id}/stop` | JWT Bearer | Stop an active timer and store computed `duration_seconds`. |
| `GET` | `/timers/logs` | JWT Bearer | List the current user's timer logs. Optional filters: `room_id`, `task_id`. |

### Chat

| Method | Route | Auth | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/rooms/{room_id}/chat` | JWT Bearer | Fetch persisted room chat history in chronological order. Optional `limit` (1–200, default 50). |

### Reports

| Method | Route | Auth | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/reports` | JWT Bearer | Retrieve the current user's stored reports. Optional `report_type` query (`DAILY` or `WEEKLY`). |
| `POST` | `/internal/reports/trigger/{report_type}` | `X-Cron-Secret` header | Enqueue a Celery report aggregation job for `daily` or `weekly` (case-insensitive). Returns `202` with `{ "status": "queued", "report_type", "task_id" }`. |

---

## WebSocket Protocol

Connect to `ws://<host>/ws/rooms/{room_id}?token=<JWT>`.

**Client → server message:**

```json
{
  "action": "chat.send",
  "data": { "message": "Hello room!" }
}
```

**Server → all connected clients in the room** (including the sender):

```json
{
  "action": "chat.send",
  "data": { "...persisted record fields..." }
}
```

Errors are sent only to the requesting client as `{ "action": "error", "data": { "detail": "..." } }`.

Supported actions:

| Action | `data` fields | Result |
| :--- | :--- | :--- |
| `task.create` | `name`, `desc`?, `eisenhower_tag`, `is_completed`? | Creates task in the WebSocket's room; broadcasts task. |
| `task.update` | `task_id` + any task fields to update | Updates owned task; broadcasts updated task. |
| `timer.start` | `task_id` | Starts timer in the room; broadcasts timer log. |
| `timer.stop` | `timer_id` | Stops owned active timer; broadcasts stopped timer log. |
| `chat.send` | `message` | Persists chat message; broadcasts chat log. |

---

## Report Aggregation

- **Daily period (UTC):** the previous UTC day (the completed day when the 00:05 UTC job runs).
- **Weekly period (UTC):** the previous ISO week, Monday → Sunday (the completed week when the Monday 00:15 UTC job runs).
- **Metrics per user:**
  - `total_focus_seconds` — sum of `timer_logs.duration_seconds` for timers started in the period.
  - `tasks_completed` — completed tasks created in the period.
  - `eisenhower_breakdown` — count of all tasks created in the period per Eisenhower tag (all four keys always present, zero-filled).
- Each Celery job fans out over **all registered users** and upserts one row per user in `student_reports` using `UNIQUE (user_id, report_type, period_start)`. Re-triggering updates existing rows.
- Celery worker runs in the same container as the API via `entrypoint.sh` (`celery ... worker --pool=solo` + `uvicorn` on `${PORT:-8000}`).

Example trigger request (see QStash scheduling below):

```bash
curl -X POST http://localhost:8000/internal/reports/trigger/daily \
  -H "X-Cron-Secret: <your-CRON_SECRET>"
```

### Scheduled Triggers (Upstash QStash)

In production, create two HTTP `POST` schedules in QStash for your deployed API URL, both with header `x-cron-secret: <CRON_SECRET>`:

| Schedule | URL | Cron expression (UTC) |
| :--- | :--- | :--- |
| Daily report | `https://<your-service>.onrender.com/internal/reports/trigger/daily` | `5 0 * * *` |
| Weekly report | `https://<your-service>.onrender.com/internal/reports/trigger/weekly` | `15 0 * * 1` |

When creating schedules through the QStash REST API (instead of the Console Headers field), prefix the forwarded header with `Upstash-Forward-`:

```bash
curl -X POST "https://qstash-us-east-1.upstash.io/v2/schedules/https://<your-service>.onrender.com/internal/reports/trigger/daily" \
  -H "Authorization: Bearer <QSTASH_TOKEN>" \
  -H "Upstash-Cron: 5 0 * * *" \
  -H "Upstash-Schedule-Id: taskflow-daily-report" \
  -H "Upstash-Method: POST" \
  -H "Upstash-Forward-X-Cron-Secret: <CRON_SECRET>" \
  -H "Content-Type: application/json" \
  -d '{}'
```

Use `Upstash-Forward-X-Cron-Secret` so QStash strips the prefix and delivers `X-Cron-Secret` to the app.

---

## Testing

The end-to-end suite lives in `tests/e2e/` and exercises the real FastAPI server, PostgreSQL, WebSockets, and a Celery worker subprocess.

```bash
# Start local Postgres + Redis first
docker compose up -d --wait db redis

# Run tests
uv run pytest -q
```

The test fixture:
- Creates a `taskflow_test` database on local PostgreSQL if needed.
- Drops and recreates tables for the test run.
- Starts a real Celery worker subprocess (`--pool=solo`) and an in-process Uvicorn server on a free port.
- Covers auth/JWT guards, room creation + task CRUD, WebSocket multi-client sync, timer start/stop persistence, and report trigger/aggregation including cron-secret protection and upsert behavior.

---

## Deployment (Render)

The repository includes a production `Dockerfile` and `entrypoint.sh` that start the Celery worker and Uvicorn in one container, honoring Render's `PORT` variable.

Recommended Render Web Service settings:

- **Branch:** `main`
- **Runtime:** Docker
- **Region:** Virginia (US East)
- **Instance Type:** Free
- **Environment Variables:**
  - `DATABASE_URL` — Neon asyncpg URL with `?ssl=require`
  - `CELERY_BROKER_URL` — Upstash Redis TLS URL (`rediss://...`)
  - `JWT_SECRET` — random 32+ character secret
  - `CRON_SECRET` — random 32+ character secret (also used in QStash `x-cron-secret` header)

Secrets belong only in the Render dashboard environment variables or your local `.env` file — never in the repository.
