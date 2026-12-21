from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Notification, User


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


async def invite_user(client, admin_tokens, email, role="employee", department_id=None):
    """Invite a user as the admin and return the response body."""
    response = await client.post(
        "/users",
        headers=auth(admin_tokens),
        json={
            "email": email,
            "full_name": "Someone",
            "role": role,
            "department_id": department_id,
        },
    )
    assert response.status_code == 201
    return {
        "user": response.json(),
        "invite_token": await invite_token_for(client, email),
    }


async def invite_token_for(client, email):
    """The token is only emailed, so read it from the newest queued invite."""
    async with AsyncSession(client.engine) as session:
        body = await session.scalar(
            select(Notification.body)
            .join(User, User.id == Notification.user_id)
            .where(User.email == email, Notification.kind == "invite")
            .order_by(Notification.id.desc())
            .limit(1)
        )
    return body.split("Invite token: ")[1].strip()


async def accept_invite(client, invite_token, password="password123"):
    return await client.post(
        "/auth/accept-invite",
        json={"invite_token": invite_token, "password": password},
    )


async def create_user(client, admin_tokens, email, role="employee", department_id=None):
    """Invite a user, accept the invite and return the new user's tokens."""
    invite = await invite_user(client, admin_tokens, email, role, department_id)
    response = await accept_invite(client, invite["invite_token"])
    assert response.status_code == 200
    return response.json()


async def create_department(client, admin_tokens, name):
    response = await client.post(
        "/departments", headers=auth(admin_tokens), json={"name": name}
    )
    assert response.status_code == 201
    return response.json()["id"]


async def user_id(client, tokens):
    return (await client.get("/me", headers=auth(tokens))).json()["id"]


async def create_request(client, company, who="alice", department="it", title="Laptop"):
    response = await client.post(
        "/requests",
        headers=auth(company["people"][who]),
        json={"title": title, "department_id": company[department]},
    )
    assert response.status_code == 201
    return response.json()["id"]


async def assign(client, company, request_id, to="it_agent", by="it_manager"):
    return await client.post(
        f"/requests/{request_id}/assign",
        headers=auth(company["people"][by]),
        json={"assignee_id": company["ids"][to]},
    )


async def set_status(client, company, request_id, status, by):
    return await client.post(
        f"/requests/{request_id}/status",
        headers=auth(company["people"][by]),
        json={"status": status},
    )
