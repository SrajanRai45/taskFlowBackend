import asyncio
from datetime import datetime, timezone

CRON_HEADERS = {"X-Cron-Secret": "test-cron-secret"}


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

    weekly_trigger = await client.post(
        "/internal/reports/trigger/WEEKLY", headers=CRON_HEADERS
    )
    assert weekly_trigger.status_code == 202, weekly_trigger.text

    daily_rows = await _poll_reports(client, user["headers"], "DAILY")
    assert len(daily_rows) == 1
    daily = daily_rows[0]
    today = datetime.now(timezone.utc).date().isoformat()
    assert daily["period_start"] == today
    assert daily["period_end"] == today
    assert daily["total_focus_seconds"] >= 1
    assert daily["tasks_completed"] == 1
    assert daily["eisenhower_breakdown"]["DO_FIRST"] == 1
    assert daily["eisenhower_breakdown"]["SCHEDULE"] == 0

    weekly_rows = await _poll_reports(client, user["headers"], "WEEKLY")
    assert len(weekly_rows) == 1
    weekly = weekly_rows[0]
    assert weekly["period_start"] <= weekly["period_end"]
    assert weekly["total_focus_seconds"] >= 1
    assert weekly["tasks_completed"] == 1
    assert weekly["eisenhower_breakdown"]["DO_FIRST"] == 1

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

    all_reports = await client.get("/reports", headers=user["headers"])
    assert all_reports.status_code == 200
    assert len(all_reports.json()) == 2

    bad_type = await client.get(
        "/reports", params={"report_type": "MONTHLY"}, headers=user["headers"]
    )
    assert bad_type.status_code == 400

    unauthenticated = await client.get("/reports")
    assert unauthenticated.status_code == 401
