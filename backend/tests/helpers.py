def auth(tokens: dict) -> dict:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


async def register(client, slug="acme", email="admin@acme.com", password="password123"):
    """Create a company with its admin and return the admin's tokens."""
    response = await client.post(
        "/auth/register",
        json={
            "company_name": slug.title(),
            "company_slug": slug,
            "email": email,
            "full_name": "Admin",
            "password": password,
        },
    )
    assert response.status_code == 201
    return response.json()


async def create_user(
    client, admin_tokens, email, role="employee", department_id=None, company="acme"
):
    """Create a user as the admin, log in as them and return their tokens."""
    response = await client.post(
        "/users",
        headers=auth(admin_tokens),
        json={
            "email": email,
            "full_name": "Someone",
            "password": "password123",
            "role": role,
            "department_id": department_id,
        },
    )
    assert response.status_code == 201
    login = await client.post(
        "/auth/login",
        json={"company_slug": company, "email": email, "password": "password123"},
    )
    assert login.status_code == 200
    return login.json()


async def create_department(client, admin_tokens, name):
    response = await client.post(
        "/departments", headers=auth(admin_tokens), json={"name": name}
    )
    assert response.status_code == 201
    return response.json()["id"]


async def user_id(client, tokens):
    return (await client.get("/me", headers=auth(tokens))).json()["id"]
