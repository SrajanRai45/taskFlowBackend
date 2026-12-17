import asyncio
import uuid
from datetime import date, datetime, time, timedelta, timezone

CRON_HEADERS = {"X-Cron-Secret": "test-cron-secret"}


def test_get_report_period_uses_completed_windows():
    from app.reports.models import ReportType
    from app.reports.tasks import get_report_period

    monday = date(2026, 12, 14)
    assert get_report_period(ReportType.DAILY, monday) == (
        date(2026, 12, 13),
        date(2026, 12, 13),
    )
    assert get_report_period(ReportType.WEEKLY, monday) == (
        date(2026, 12, 7),
        date(2026, 12, 13),
    )
    sunday = date(2026, 12, 20)
    assert get_report_period(ReportType.WEEKLY, sunday) == (
        date(2026, 12, 7),
        date(2026, 12, 13),
    )


async def _move_activity_to_day(
    task_id: str, timer_id: str, target_day: date, duration_seconds: int
) -> None:
    from sqlalchemy import update

    from app.database import AsyncSessionLocal
    from app.tasks.models import Task
    from app.timers.models import TimerLog

    start = datetime.combine(target_day, time(12, 0, 0), tzinfo=timezone.utc)
    end = start + timedelta(seconds=duration_seconds)
    async with AsyncSessionLocal() as session:
        await session.execute(
            update(Task)
            .where(Task.id == uuid.UUID(task_id))
            .values(created_at=start)
        )
        await session.execute(
            update(TimerLog)
            .where(TimerLog.id == uuid.UUID(timer_id))
            .values(
                started_at=start,
                ended_at=end,
                duration_seconds=duration_seconds,
            )
        )
        await session.commit()


async def _poll_reports(
    client,
    headers,
    report_type: str,
    predicate=None,
    timeout: float = 20,
) -> list[dict]:
    deadline = asyncio.get_event_loop().time() + timeout
    last_rows: list[dict] = []
    while asyncio.get_event_loop().time() < deadline:
        response = await client.get(
            "/reports", params={"report_type": report_type}, headers=headers
        )
        assert response.status_code == 200, response.text
        last_rows = response.json()
        if last_rows and (predicate is None or predicate(last_rows)):
            return last_rows
        await asyncio.sleep(0.2)
    raise AssertionError(
        f"Report {report_type} was not generated in time; last response: {last_rows}"
    )


async def test_timer_persistence_and_report_aggregation(client, make_user):
    user = await make_user()

    task_response = await client.post(
        "/tasks",
        json={
            "name": "Focused work",
            "eisenhower_tag": "DO_FIRST",
            "is_completed": True,
        },
        headers=user["headers"],
    )
    assert task_response.status_code == 201
    task_id = task_response.json()["id"]

    start_response = await client.post(
        "/timers/start", json={"task_id": task_id}, headers=user["headers"]
    )
    assert start_response.status_code == 201, start_response.text
    timer = start_response.json()
    assert timer["ended_at"] is None
    assert timer["duration_seconds"] == 0

    await asyncio.sleep(1.05)

    stop_response = await client.post(
        f"/timers/{timer['id']}/stop", headers=user["headers"]
    )
    assert stop_response.status_code == 200, stop_response.text
    stopped = stop_response.json()
    assert stopped["ended_at"] is not None
    assert stopped["duration_seconds"] >= 1

    stop_again = await client.post(
        f"/timers/{timer['id']}/stop", headers=user["headers"]
    )
    assert stop_again.status_code == 400

    logs_response = await client.get("/timers/logs", headers=user["headers"])
    assert logs_response.status_code == 200
    logs = logs_response.json()
    assert len(logs) == 1
    assert logs[0]["id"] == timer["id"]
    assert logs[0]["duration_seconds"] == stopped["duration_seconds"]

    today = datetime.now(timezone.utc).date()
    yesterday = today - timedelta(days=1)
    await _move_activity_to_day(
        task_id, timer["id"], yesterday, stopped["duration_seconds"]
    )

    missing_secret = await client.post("/internal/reports/trigger/DAILY")
    assert missing_secret.status_code == 401

    wrong_secret = await client.post(
        "/internal/reports/trigger/DAILY",
        headers={"X-Cron-Secret": "wrong-secret"},
    )
    assert wrong_secret.status_code == 401

    invalid_type = await client.post(
        "/internal/reports/trigger/MONTHLY", headers=CRON_HEADERS
    )
    assert invalid_type.status_code == 400

    daily_trigger = await client.post(
        "/internal/reports/trigger/DAILY", headers=CRON_HEADERS
    )
    assert daily_trigger.status_code == 202, daily_trigger.text
    assert daily_trigger.json()["status"] == "queued"
    assert daily_trigger.json()["report_type"] == "DAILY"

    daily_rows = await _poll_reports(client, user["headers"], "DAILY")
    assert len(daily_rows) == 1
    daily = daily_rows[0]
    assert daily["period_start"] == yesterday.isoformat()
    assert daily["period_end"] == yesterday.isoformat()
    assert daily["total_focus_seconds"] >= 1
    assert daily["tasks_completed"] == 1
    assert daily["eisenhower_breakdown"]["DO_FIRST"] == 1
    assert daily["eisenhower_breakdown"]["SCHEDULE"] == 0

    previous_generated_at = daily["generated_at"]
    retrigger = await client.post(
        "/internal/reports/trigger/DAILY", headers=CRON_HEADERS
    )
    assert retrigger.status_code == 202
    updated_rows = await _poll_reports(
        client,
        user["headers"],
        "DAILY",
        predicate=lambda rows: rows[0]["generated_at"] != previous_generated_at,
    )
    assert len(updated_rows) == 1
    assert updated_rows[0]["id"] == daily["id"]

    current_week_start = today - timedelta(days=today.weekday())
    expected_week_start = current_week_start - timedelta(days=7)
    expected_week_end = current_week_start - timedelta(days=1)
    previous_week_day = expected_week_start + timedelta(days=2)
    await _move_activity_to_day(
        task_id, timer["id"], previous_week_day, stopped["duration_seconds"]
    )

    weekly_trigger = await client.post(
        "/internal/reports/trigger/WEEKLY", headers=CRON_HEADERS
    )
    assert weekly_trigger.status_code == 202, weekly_trigger.text

    weekly_rows = await _poll_reports(client, user["headers"], "WEEKLY")
    assert len(weekly_rows) == 1
    weekly = weekly_rows[0]
    assert weekly["period_start"] == expected_week_start.isoformat()
    assert weekly["period_end"] == expected_week_end.isoformat()
    assert weekly["total_focus_seconds"] >= 1
    assert weekly["tasks_completed"] == 1
    assert weekly["eisenhower_breakdown"]["DO_FIRST"] == 1

    all_reports = await client.get("/reports", headers=user["headers"])
    assert all_reports.status_code == 200
    assert len(all_reports.json()) == 2

    bad_type = await client.get(
        "/reports", params={"report_type": "MONTHLY"}, headers=user["headers"]
    )
    assert bad_type.status_code == 400

    unauthenticated = await client.get("/reports")
    assert unauthenticated.status_code == 401
