async def test_room_creation_and_task_crud(client, make_user):
    user = await make_user()
    other_user = await make_user()

    room_response = await client.post(
        "/rooms", json={"name": "Study Room"}, headers=user["headers"]
    )
    assert room_response.status_code == 201, room_response.text
    room = room_response.json()
    assert room["name"] == "Study Room"
    assert room["owner_id"] == user["id"]
    assert room["is_active"] is True
    room_id = room["id"]

    task_response = await client.post(
        "/tasks",
        json={
            "name": "Math assignment",
            "desc": "Algebra problems",
            "eisenhower_tag": "DO_FIRST",
            "room_id": room_id,
        },
        headers=user["headers"],
    )
    assert task_response.status_code == 201, task_response.text
    task = task_response.json()
    assert task["name"] == "Math assignment"
    assert task["desc"] == "Algebra problems"
    assert task["eisenhower_tag"] == "DO_FIRST"
    assert task["room_id"] == room_id
    assert task["user_id"] == user["id"]
    assert task["is_completed"] is False

    second_response = await client.post(
        "/tasks",
        json={"name": "Read chapter", "eisenhower_tag": "SCHEDULE"},
        headers=user["headers"],
    )
    assert second_response.status_code == 201
    second_task = second_response.json()
    assert second_task["room_id"] is None

    all_tasks = await client.get("/tasks", headers=user["headers"])
    assert all_tasks.status_code == 200
    assert {item["id"] for item in all_tasks.json()} == {
        task["id"],
        second_task["id"],
    }

    by_room = await client.get(
        "/tasks", params={"room_id": room_id}, headers=user["headers"]
    )
    assert [item["id"] for item in by_room.json()] == [task["id"]]

    by_tag = await client.get(
        "/tasks", params={"eisenhower_tag": "SCHEDULE"}, headers=user["headers"]
    )
    assert [item["id"] for item in by_tag.json()] == [second_task["id"]]

    update_response = await client.patch(
        f"/tasks/{task['id']}",
        json={"desc": "Updated", "is_completed": True, "eisenhower_tag": "DELEGATE"},
        headers=user["headers"],
    )
    assert update_response.status_code == 200
    updated = update_response.json()
    assert updated["desc"] == "Updated"
    assert updated["is_completed"] is True
    assert updated["eisenhower_tag"] == "DELEGATE"

    other_patch = await client.patch(
        f"/tasks/{task['id']}",
        json={"name": "Hacked"},
        headers=other_user["headers"],
    )
    assert other_patch.status_code == 404

    other_delete = await client.delete(
        f"/tasks/{task['id']}", headers=other_user["headers"]
    )
    assert other_delete.status_code == 404

    delete_response = await client.delete(
        f"/tasks/{task['id']}", headers=user["headers"]
    )
    assert delete_response.status_code == 204

    remaining = await client.get("/tasks", headers=user["headers"])
    assert [item["id"] for item in remaining.json()] == [second_task["id"]]

    invalid_tag = await client.post(
        "/tasks",
        json={"name": "Bad tag", "eisenhower_tag": "NOT_A_TAG"},
        headers=user["headers"],
    )
    assert invalid_tag.status_code == 422

    missing_room = await client.post(
        "/tasks",
        json={
            "name": "Ghost room task",
            "eisenhower_tag": "ELIMINATE",
            "room_id": "00000000-0000-0000-0000-000000000001",
        },
        headers=user["headers"],
    )
    assert missing_room.status_code == 404
