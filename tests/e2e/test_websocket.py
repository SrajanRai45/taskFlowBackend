import asyncio
import json

import pytest
import websockets


async def _recv_json(websocket) -> dict:
    raw = await asyncio.wait_for(websocket.recv(), timeout=5)
    return json.loads(raw)


async def test_websocket_realtime_sync(base_url, client, make_user):
    user1 = await make_user()
    user2 = await make_user()

    room_response = await client.post(
        "/rooms", json={"name": "Realtime Room"}, headers=user1["headers"]
    )
    assert room_response.status_code == 201
    room_id = room_response.json()["id"]

    ws_url = base_url.replace("http://", "ws://") + f"/ws/rooms/{room_id}"
    async with (
        websockets.connect(f"{ws_url}?token={user1['token']}") as ws1,
        websockets.connect(f"{ws_url}?token={user2['token']}") as ws2,
    ):
        await ws1.send(
            json.dumps(
                {
                    "action": "task.create",
                    "data": {
                        "name": "WS Task",
                        "desc": "Created over websocket",
                        "eisenhower_tag": "SCHEDULE",
                    },
                }
            )
        )
        msg1 = await _recv_json(ws1)
        msg2 = await _recv_json(ws2)
        for message in (msg1, msg2):
            assert message["action"] == "task.create"
            assert message["data"]["name"] == "WS Task"
            assert message["data"]["room_id"] == room_id
            assert message["data"]["user_id"] == user1["id"]
        task_id = msg1["data"]["id"]

        tasks = (await client.get("/tasks", headers=user1["headers"])).json()
        assert any(task["id"] == task_id for task in tasks)

        await ws1.send(
            json.dumps(
                {
                    "action": "task.update",
                    "data": {"task_id": task_id, "is_completed": True},
                }
            )
        )
        update1 = await _recv_json(ws1)
        update2 = await _recv_json(ws2)
        for message in (update1, update2):
            assert message["action"] == "task.update"
            assert message["data"]["id"] == task_id
            assert message["data"]["is_completed"] is True

        await ws1.send(
            json.dumps({"action": "timer.start", "data": {"task_id": task_id}})
        )
        timer_msg1 = await _recv_json(ws1)
        timer_msg2 = await _recv_json(ws2)
        for message in (timer_msg1, timer_msg2):
            assert message["action"] == "timer.start"
            assert message["data"]["task_id"] == task_id
            assert message["data"]["room_id"] == room_id
            assert message["data"]["ended_at"] is None
        timer_id = timer_msg1["data"]["id"]

        await ws2.send(
            json.dumps({"action": "chat.send", "data": {"message": "hello room"}})
        )
        chat1 = await _recv_json(ws1)
        chat2 = await _recv_json(ws2)
        for message in (chat1, chat2):
            assert message["action"] == "chat.send"
            assert message["data"]["message"] == "hello room"
            assert message["data"]["user_id"] == user2["id"]

        await ws1.send(
            json.dumps({"action": "timer.stop", "data": {"timer_id": timer_id}})
        )
        stop1 = await _recv_json(ws1)
        stop2 = await _recv_json(ws2)
        for message in (stop1, stop2):
            assert message["action"] == "timer.stop"
            assert message["data"]["id"] == timer_id
            assert message["data"]["ended_at"] is not None
            assert message["data"]["duration_seconds"] >= 0

        await ws1.send(json.dumps({"action": "unknown.action", "data": {}}))
        error_message = await _recv_json(ws1)
        assert error_message["action"] == "error"

    history_response = await client.get(
        f"/rooms/{room_id}/chat", headers=user2["headers"]
    )
    assert history_response.status_code == 200
    history = history_response.json()
    assert len(history) == 1
    assert history[0]["message"] == "hello room"
    assert history[0]["user_id"] == user2["id"]

    logs_response = await client.get("/timers/logs", headers=user1["headers"])
    assert logs_response.status_code == 200
    logs = logs_response.json()
    assert len(logs) == 1
    assert logs[0]["id"] == timer_id
    assert logs[0]["ended_at"] is not None


async def test_websocket_rejects_invalid_token(base_url, client, make_user):
    user = await make_user()
    room_response = await client.post(
        "/rooms", json={"name": "Guarded Room"}, headers=user["headers"]
    )
    room_id = room_response.json()["id"]
    ws_url = base_url.replace("http://", "ws://") + f"/ws/rooms/{room_id}"

    with pytest.raises(websockets.exceptions.InvalidStatus):
        async with websockets.connect(f"{ws_url}?token=invalid-token") as ws:
            await ws.recv()
