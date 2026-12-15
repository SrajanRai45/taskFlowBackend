import asyncio
import os
import socket
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from urllib.parse import urlparse

import asyncpg
import httpx
import pytest
import uvicorn

ROOT = Path(__file__).resolve().parents[2]

TEST_DB_URL = os.environ.get(
    "TEST_DB_URL",
    "postgresql+asyncpg://taskflow:taskflow@localhost:5432/taskflow_test",
)
TEST_BROKER_URL = os.environ.get(
    "TEST_CELERY_BROKER_URL", "redis://localhost:6379/0"
)
JWT_SECRET = "test-jwt-secret-at-least-32-bytes-long"
CRON_SECRET = "test-cron-secret"

os.environ["DATABASE_URL"] = TEST_DB_URL
os.environ["JWT_SECRET"] = JWT_SECRET
os.environ["CELERY_BROKER_URL"] = TEST_BROKER_URL
os.environ["CRON_SECRET"] = CRON_SECRET


async def _ensure_test_database() -> None:
    parsed = urlparse(TEST_DB_URL.replace("+asyncpg", ""))
    db_name = parsed.path.lstrip("/")
    admin_dsn = (
        f"postgresql://{parsed.username}:{parsed.password}"
        f"@{parsed.hostname}:{parsed.port or 5432}/postgres"
    )
    connection = await asyncpg.connect(admin_dsn)
    try:
        exists = await connection.fetchval(
            "SELECT 1 FROM pg_database WHERE datname = $1", db_name
        )
        if not exists:
            await connection.execute(f'CREATE DATABASE "{db_name}"')
    finally:
        await connection.close()


async def _wait_for_worker(log_path: Path, process: asyncio.subprocess.Process) -> None:
    for _ in range(300):
        if process.returncode is not None:
            output = log_path.read_text(errors="ignore") if log_path.exists() else ""
            raise RuntimeError(
                f"Celery worker exited early ({process.returncode}):\n{output}"
            )
        if log_path.exists() and "ready." in log_path.read_text(errors="ignore"):
            return
        await asyncio.sleep(0.1)
    output = log_path.read_text(errors="ignore") if log_path.exists() else ""
    raise TimeoutError(f"Celery worker did not become ready:\n{output}")


@pytest.fixture(scope="session")
async def base_url():
    await _ensure_test_database()

    from app.database import Base, engine
    from app.main import app

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
        await connection.run_sync(Base.metadata.create_all)

    log_path = Path(tempfile.gettempdir()) / f"taskflow-celery-{uuid.uuid4().hex}.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "src") + (
        os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""
    )
    worker_log = log_path.open("wb")
    worker = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "celery",
        "-A",
        "app.reports.tasks.celery_app",
        "worker",
        "--loglevel=INFO",
        "--pool=solo",
        "--concurrency=1",
        "--without-gossip",
        "--without-mingle",
        "--without-heartbeat",
        stdout=worker_log,
        stderr=subprocess.STDOUT,
        cwd=str(ROOT),
        env=env,
    )
    await _wait_for_worker(log_path, worker)

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", 0))
    sock.listen(128)
    port = sock.getsockname()[1]
    config = uvicorn.Config(app=app, log_level="warning", lifespan="on")
    server = uvicorn.Server(config)
    serve_task = asyncio.create_task(server.serve(sockets=[sock]))
    for _ in range(200):
        if server.started:
            break
        await asyncio.sleep(0.05)
    else:
        raise RuntimeError("Uvicorn server did not start")

    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        await serve_task
        sock.close()
        worker.terminate()
        try:
            await asyncio.wait_for(worker.wait(), timeout=10)
        except TimeoutError:
            worker.kill()
            await worker.wait()
        worker_log.close()
        if log_path.exists():
            log_path.unlink()


@pytest.fixture
async def client(base_url):
    async with httpx.AsyncClient(base_url=base_url, timeout=15) as http_client:
        yield http_client


@pytest.fixture
def make_user(client):
    async def _make_user(username: str | None = None, password: str = "password123"):
        username = username or f"user_{uuid.uuid4().hex[:10]}"
        email = f"{username}@example.com"
        register_response = await client.post(
            "/auth/register",
            json={"username": username, "email": email, "password": password},
        )
        assert register_response.status_code == 201, register_response.text
        user = register_response.json()
        login_response = await client.post(
            "/auth/login",
            json={"username": username, "password": password},
        )
        assert login_response.status_code == 200, login_response.text
        token = login_response.json()["access_token"]
        return {
            "id": user["id"],
            "username": username,
            "email": email,
            "password": password,
            "token": token,
            "headers": {"Authorization": f"Bearer {token}"},
        }

    return _make_user
