import uuid


async def test_register_login_and_jwt_guard(client):
    username = f"auth_{uuid.uuid4().hex[:10]}"
    email = f"{username}@example.com"
    payload = {"username": username, "email": email, "password": "password123"}

    response = await client.post("/auth/register", json=payload)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["username"] == username
    assert body["email"] == email
    assert "hashed_password" not in body
    assert "password" not in body

    duplicate = await client.post("/auth/register", json=payload)
    assert duplicate.status_code == 409

    wrong_password = await client.post(
        "/auth/login", json={"username": username, "password": "wrong-password"}
    )
    assert wrong_password.status_code == 401

    login_response = await client.post(
        "/auth/login", json={"username": username, "password": "password123"}
    )
    assert login_response.status_code == 200
    login_body = login_response.json()
    assert login_body["token_type"] == "bearer"
    token = login_body["access_token"]

    email_login = await client.post(
        "/auth/login", json={"username": email, "password": "password123"}
    )
    assert email_login.status_code == 200

    no_token = await client.get("/tasks")
    assert no_token.status_code == 401

    bad_token = await client.get(
        "/tasks", headers={"Authorization": "Bearer not-a-valid-token"}
    )
    assert bad_token.status_code == 401

    authorized = await client.get(
        "/tasks", headers={"Authorization": f"Bearer {token}"}
    )
    assert authorized.status_code == 200
    assert authorized.json() == []
