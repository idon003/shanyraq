from tests.helpers import auth, register


async def test_register_then_login_and_read_profile(client):
    await register(client)

    response = await client.post(
        "/auth/login",
        json={
            "company_slug": "acme",
            "email": "admin@acme.com",
            "password": "password123",
        },
    )
    assert response.status_code == 200

    me = await client.get("/me", headers=auth(response.json()))
    assert me.status_code == 200
    assert me.json()["email"] == "admin@acme.com"
    assert me.json()["role"] == "admin"


async def test_email_is_case_insensitive(client):
    await register(client, email="Admin@Acme.com")

    response = await client.post(
        "/auth/login",
        json={
            "company_slug": "acme",
            "email": "ADMIN@acme.com",
            "password": "password123",
        },
    )
    assert response.status_code == 200


async def test_duplicate_company_slug_is_rejected(client):
    await register(client)

    response = await client.post(
        "/auth/register",
        json={
            "company_name": "Other",
            "company_slug": "acme",
            "email": "other@example.com",
            "full_name": "Other",
            "password": "password123",
        },
    )
    assert response.status_code == 409


async def test_short_password_is_rejected(client):
    response = await client.post(
        "/auth/register",
        json={
            "company_name": "Acme",
            "company_slug": "acme",
            "email": "admin@acme.com",
            "full_name": "Admin",
            "password": "short",
        },
    )
    assert response.status_code == 422


async def test_login_fails_with_wrong_password_or_company(client):
    await register(client)

    wrong_password = await client.post(
        "/auth/login",
        json={"company_slug": "acme", "email": "admin@acme.com", "password": "nope-nope"},
    )
    wrong_company = await client.post(
        "/auth/login",
        json={"company_slug": "other", "email": "admin@acme.com", "password": "password123"},
    )
    assert wrong_password.status_code == 401
    assert wrong_company.status_code == 401
    # Same message for both, so the response does not reveal which part was wrong.
    assert wrong_password.json() == wrong_company.json()


async def test_same_email_can_exist_in_two_companies(client):
    await register(client, slug="acme", email="sam@example.com")
    await register(client, slug="globex", email="sam@example.com")

    for slug in ("acme", "globex"):
        response = await client.post(
            "/auth/login",
            json={"company_slug": slug, "email": "sam@example.com", "password": "password123"},
        )
        assert response.status_code == 200


async def test_requests_without_a_valid_token_are_rejected(client):
    assert (await client.get("/me")).status_code == 401
    bad = {"Authorization": "Bearer not-a-real-token"}
    assert (await client.get("/me", headers=bad)).status_code == 401


async def test_refresh_token_cannot_be_used_as_access_token(client):
    tokens = await register(client)

    response = await client.get(
        "/me", headers={"Authorization": f"Bearer {tokens['refresh_token']}"}
    )
    assert response.status_code == 401


async def test_refresh_returns_new_working_tokens(client):
    tokens = await register(client)

    response = await client.post(
        "/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
    )
    assert response.status_code == 200
    assert (await client.get("/me", headers=auth(response.json()))).status_code == 200


async def test_access_token_cannot_be_used_to_refresh(client):
    tokens = await register(client)

    response = await client.post(
        "/auth/refresh", json={"refresh_token": tokens["access_token"]}
    )
    assert response.status_code == 401
