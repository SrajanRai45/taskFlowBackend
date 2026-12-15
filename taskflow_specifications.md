## A. SPECIFICATIONS RULES
1. make sure you create only the things mentioned  
2. do not create something out of the list
3. you can use existing repos online for references  
  
## B. TECH STACK
1. use fastapi with uv tool chain using pyproject.toml  
2. make rest api async nature   
3. connect with async pg using sql alchamy  
4. use jwt for authentication the normal way  
5. use argon2id with pwdlib to hash passwords of users  
6. use docker  to containerize 
7. docker compose to orchestrate the postgresql
8. use pydantic for data modeling
9. use celery for background jobs
10. pytest for end to end testing or any tool you may find acceptable

## C. ARCHITECTURE

### 1. HIGH-LEVEL DESIGN (HLD)

#### 1.1 Architectural Style
- **Pattern:** Asynchronous Modular Monolith
- **Runtime & Tooling:** FastAPI managed via `uv` (`pyproject.toml`), async REST endpoints, and persistent WebSockets
- **Persistence:** Single PostgreSQL database accessed asynchronously via `asyncpg` and SQLAlchemy
- **Background Processing:** Celery worker triggered via a secret-guarded HTTP cron webhook (`POST /internal/reports/trigger/{report_type}`) for daily and weekly report aggregation
- **Deployment:** Containerized with Docker (`Dockerfile`) and orchestrated locally with Docker Compose (`docker-compose.yml`)

#### 1.2 System Components
1. **Auth Service & Middleware (`auth`)**
   - Handles user registration and login using Argon2id password hashing (`pwdlib`) and JWT issuance.
   - Enforces authentication via a FastAPI dependency guard across protected REST routes and WebSocket connections.
2. **User Dashboard (Client Interface)**
   - Post-authentication client layer that requests rooms, maintains a persistent WebSocket connection with `RoomService`, and displays study reports and task metrics.
3. **Room Service (`rooms`)**
   - Central multi-user room coordinator managing room lifecycle, active WebSocket connections per room, and event routing to `TasksService`, `TimerService`, and `ChatService`.
4. **Tasks Service (`tasks`)**
   - Manages async CRUD operations and Eisenhower prioritization tags (`eisenhower_tag`) for user and room tasks.
5. **Timer Service (`timers`)**
   - Tracks stateless focus sessions by recording `started_at`, `ended_at`, and `duration_seconds` in `timer_logs`.
6. **Chat Service (`chat`)**
   - Persists room messages to `chat_logs` and retrieves room message history.
7. **Scheduled Report Worker & Report Service (`reports`)**
   - **Internal Cron Trigger & Celery Worker:** Secret-guarded trigger endpoint (`POST /internal/reports/trigger/{report_type}`) enqueues Celery daily/weekly jobs that read `timer_logs` and `tasks` from PostgreSQL and update aggregated rows in `student_reports`.
   - **Report Read Layer:** Exposes a JWT-guarded endpoint (`GET /reports`) to serve stored `student_reports` metrics to the User Dashboard.

#### 1.3 Core Data Flows
1. **Authentication Flow:** `User` sends credentials to `AuthService` -> `AuthService` verifies Argon2id hash (`pwdlib`) and returns a `JWT` -> client includes `Authorization: Bearer <token>` on subsequent requests validated by the auth dependency guard.
2. **Multi-User Room & Real-Time Flow:** `User Dashboard` requests a room -> `RoomService` creates/returns `room_id` -> client establishes a persistent WebSocket (`/ws/rooms/{room_id}`) -> real-time events (`task`, `timer`, `chat`) are delegated to `TasksService`, `TimerService`, or `ChatService`, persisted to PostgreSQL, and broadcast to room participants.
3. **Scheduled Reporting Flow:** External HTTP scheduler sends a signed/secret `POST` request to `/internal/reports/trigger/{report_type}` -> FastAPI enqueues the Celery task -> Celery worker queries `timer_logs` and `tasks` from PostgreSQL and upserts aggregated metrics into `student_reports` -> `User Dashboard` fetches stored metrics via `GET /reports`.

---

### 2. LOW-LEVEL DESIGN (LLD)

#### 2.1 Entities & PostgreSQL Schema (Async SQLAlchemy)

1. **`user` (`users` table)**
   - `id`: `UUID` (Primary Key)
   - `username`: `VARCHAR(100)` (`UNIQUE`, `NOT NULL`)
   - `email`: `VARCHAR(255)` (`UNIQUE`, `NOT NULL`, indexed)
   - `hashed_password`: `VARCHAR(255)` (`NOT NULL`, Argon2id via `pwdlib`)
   - `created_at`: `TIMESTAMPTZ` (default `now()`)

2. **`room` (`rooms` table)**
   - `id`: `UUID` (Primary Key)
   - `name`: `VARCHAR(120)` (`NOT NULL`)
   - `owner_id`: `UUID` (Foreign Key -> `users.id`, `NOT NULL`)
   - `is_active`: `BOOLEAN` (default `True`)
   - `created_at`: `TIMESTAMPTZ` (default `now()`)

3. **`task` (`tasks` table)**
   - `id`: `UUID` (Primary Key)
   - `user_id`: `UUID` (Foreign Key -> `users.id`, `NOT NULL`, indexed)
   - `room_id`: `UUID` (Foreign Key -> `rooms.id`, `NULLABLE`, indexed)
   - `name`: `VARCHAR(200)` (`NOT NULL`)
   - `desc`: `TEXT` (`NULLABLE`)
   - `eisenhower_tag`: `ENUM('DO_FIRST', 'SCHEDULE', 'DELEGATE', 'ELIMINATE')` (`NOT NULL`)
   - `is_completed`: `BOOLEAN` (default `False`)
   - `created_at`: `TIMESTAMPTZ` (default `now()`)

4. **`timer` (`timer_logs` table)**
   - `id`: `UUID` (Primary Key)
   - `user_id`: `UUID` (Foreign Key -> `users.id`, `NOT NULL`, indexed)
   - `task_id`: `UUID` (Foreign Key -> `tasks.id`, `NOT NULL`, indexed)
   - `room_id`: `UUID` (Foreign Key -> `rooms.id`, `NULLABLE`)
   - `started_at`: `TIMESTAMPTZ` (`NOT NULL`, indexed)
   - `ended_at`: `TIMESTAMPTZ` (`NULLABLE`; `NULL` while active)
   - `duration_seconds`: `INTEGER` (default `0`, calculated on stop)

5. **`chat` (`chat_logs` table)**
   - `id`: `UUID` (Primary Key)
   - `room_id`: `UUID` (Foreign Key -> `rooms.id`, `NOT NULL`, indexed)
   - `user_id`: `UUID` (Foreign Key -> `users.id`, `NOT NULL`)
   - `message`: `TEXT` (`NOT NULL`)
   - `created_at`: `TIMESTAMPTZ` (default `now()`, indexed)

6. **`student_report` (`student_reports` table)**
   - `id`: `UUID` (Primary Key)
   - `user_id`: `UUID` (Foreign Key -> `users.id`, `NOT NULL`, indexed)
   - `report_type`: `ENUM('DAILY', 'WEEKLY')` (`NOT NULL`)
   - `period_start`: `DATE` (`NOT NULL`)
   - `period_end`: `DATE` (`NOT NULL`)
   - `total_focus_seconds`: `INTEGER` (default `0`)
   - `tasks_completed`: `INTEGER` (default `0`)
   - `eisenhower_breakdown`: `JSONB` (default `{}`)
   - `generated_at`: `TIMESTAMPTZ` (default `now()`)
   - **Constraint:** `UNIQUE (user_id, report_type, period_start)`

#### 2.2 Modular Monolith Directory Structure

```text
project-root/
├── pyproject.toml
├── uv.lock
├── Dockerfile
├── docker-compose.yml
├── entrypoint.sh                    # Starts Celery worker + Uvicorn FastAPI process
├── src/
│   └── app/
│       ├── main.py                  # FastAPI app initialization & router registration
│       ├── config.py                # Pydantic BaseSettings (DB_URL, JWT_SECRET, CELERY_BROKER_URL, CRON_SECRET)
│       ├── database.py              # Async SQLAlchemy engine & async_sessionmaker
│       ├── auth/
│       │   ├── router.py            # POST /auth/register, POST /auth/login
│       │   ├── service.py           # AuthService (pwdlib Argon2id + JWT encode/decode)
│       │   ├── dependencies.py      # FastAPI JWT dependency guard (REST & WebSocket)
│       │   ├── models.py            # User ORM model
│       │   └── schemas.py           # Pydantic request/response schemas
│       ├── rooms/
│       │   ├── router.py            # POST /rooms, WS /ws/rooms/{room_id}
│       │   ├── service.py           # RoomService & WebSocket ConnectionManager
│       │   ├── models.py            # Room ORM model
│       │   └── schemas.py           # Pydantic room & WebSocket event schemas
│       ├── tasks/
│       │   ├── router.py            # /tasks async CRUD endpoints
│       │   ├── service.py           # TasksService
│       │   ├── models.py            # Task ORM model
│       │   └── schemas.py           # Pydantic task schemas
│       ├── timers/
│       │   ├── router.py            # /timers/start, /timers/{timer_id}/stop, /timers/logs
│       │   ├── service.py           # TimerService
│       │   ├── models.py            # TimerLog ORM model
│       │   └── schemas.py           # Pydantic timer schemas
│       ├── chat/
│       │   ├── router.py            # GET /rooms/{room_id}/chat
│       │   ├── service.py           # ChatService
│       │   ├── models.py            # ChatLog ORM model
│       │   └── schemas.py           # Pydantic chat schemas
│       └── reports/
│           ├── router.py            # GET /reports, POST /internal/reports/trigger/{report_type}
│           ├── service.py           # ReportService
│           ├── tasks.py             # Celery daily/weekly report aggregation tasks
│           ├── models.py            # StudentReport ORM model
│           └── schemas.py           # Pydantic report schemas
└── tests/
    └── e2e/                         # pytest async end-to-end tests
```

#### 2.3 Service Responsibilities & Method Contracts

- **`AuthService`**
  - `hash_password(plain: str) -> str` / `verify_password(plain: str, hashed: str) -> bool` using `pwdlib` (`Argon2Hasher`).
  - `create_access_token(user_id: UUID) -> str` / `decode_access_token(token: str) -> UUID`.
- **`RoomService` & `ConnectionManager`**
  - `create_room(owner_id: UUID, data: RoomCreate) -> Room`
  - `connect(room_id: UUID, websocket: WebSocket)` / `disconnect(room_id: UUID, websocket: WebSocket)` / `broadcast(room_id: UUID, event: WSEvent)`
  - Dispatches WebSocket actions (`task.create`, `task.update`, `timer.start`, `timer.stop`, `chat.send`) to `TasksService`, `TimerService`, and `ChatService`, then broadcasts updates to connected room clients.
- **`TasksService`**
  - `create_task(user_id: UUID, data: TaskCreate) -> Task`
  - `list_tasks(user_id: UUID, room_id: UUID | None, eisenhower_tag: str | None) -> list[Task]`
  - `update_task(task_id: UUID, user_id: UUID, data: TaskUpdate) -> Task`
  - `delete_task(task_id: UUID, user_id: UUID) -> None`
- **`TimerService`**
  - `start_timer(user_id: UUID, task_id: UUID, room_id: UUID | None) -> TimerLog`: inserts a new row with `started_at = now()` and `ended_at = None`.
  - `stop_timer(timer_id: UUID, user_id: UUID) -> TimerLog`: sets `ended_at = now()` and computes `duration_seconds = int((ended_at - started_at).total_seconds())`.
- **`ChatService`**
  - `save_message(room_id: UUID, user_id: UUID, message: str) -> ChatLog`
  - `get_room_history(room_id: UUID, limit: int = 50) -> list[ChatLog]`
- **`ReportService` & Celery Tasks**
  - `generate_daily_report()` & `generate_weekly_report()`: Celery jobs triggered via `/internal/reports/trigger/{report_type}` querying `timer_logs` and `tasks` over the target interval and upserting aggregated metrics into `student_reports`.
  - `get_user_reports(user_id: UUID, report_type: str) -> list[StudentReport]`: queries `student_reports` for dashboard visualization.

#### 2.4 API & WebSocket Endpoints

| Protocol | Route | Auth Guard | Handler | Description |
| :--- | :--- | :--- | :--- | :--- |
| `POST` | `/auth/register` | Public | `AuthService` | Register user with Argon2id password hash |
| `POST` | `/auth/login` | Public | `AuthService` | Authenticate user and issue JWT |
| `POST` | `/rooms` | JWT Bearer | `RoomService` | Create multi-user room and return `room_id` |
| `WS` | `/ws/rooms/{room_id}` | JWT Token | `RoomService` | Persistent bidirectional sync for tasks, timers, and chat |
| `GET / POST` | `/tasks` | JWT Bearer | `TasksService` | List or create tasks with `eisenhower_tag` |
| `PATCH / DELETE` | `/tasks/{task_id}` | JWT Bearer | `TasksService` | Update or delete an existing task |
| `POST` | `/timers/start` | JWT Bearer | `TimerService` | Start a new `timer_log` entry |
| `POST` | `/timers/{timer_id}/stop` | JWT Bearer | `TimerService` | Stop active `timer_log` and save `duration_seconds` |
| `GET` | `/rooms/{room_id}/chat` | JWT Bearer | `ChatService` | Fetch persisted `chat_logs` for a room |
| `GET` | `/reports` | JWT Bearer | `ReportService` | Retrieve daily/weekly metrics from `student_reports` |
| `POST` | `/internal/reports/trigger/{report_type}` | Cron Secret Header | `ReportService` | Enqueue Celery daily/weekly report aggregation job |

#### 2.5 Containerization & Testing
- **Docker & Docker Compose:**
  - `Dockerfile` with `entrypoint.sh` running the FastAPI ASGI server alongside the Celery worker process in a single container for PaaS deployment.
  - `docker-compose.yml` orchestrating the application container, PostgreSQL database, and Celery broker for local development and testing.
- **End-to-End Testing (`pytest`):**
  - Async test suite using `pytest` + `httpx.AsyncClient` covering auth registration/login JWT guards, room creation, WebSocket messaging/sync, task CRUD, timer start/stop persistence, and report trigger/aggregation against PostgreSQL.