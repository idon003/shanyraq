import asyncio
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.models import User
from tests.helpers import (
    accept_invite,
    auth,
    create_user,
    invite_token_for,
    invite_user,
    register,
)


async def login(client, email, password="password123"):
    return await client.post(
        "/auth/login",
        json={"company_slug": "acme", "email": email, "password": password},
    )


async def test_invited_user_cannot_log_in_before_accepting(client):
    admin = await register(client)
    invite = await invite_user(client, admin, "sam@acme.com")

    assert invite["user"]["is_active"] is False
    assert (await login(client, "sam@acme.com")).status_code == 401


async def test_accepting_an_invite_sets_the_password(client):
    admin = await register(client)
    invite = await invite_user(client, admin, "sam@acme.com")

    response = await accept_invite(client, invite["invite_token"], "my-own-password")
    assert response.status_code == 200

    me = await client.get("/me", headers=auth(response.json()))
    assert me.json()["email"] == "sam@acme.com"
    assert me.json()["is_active"] is True
    assert (await login(client, "sam@acme.com", "my-own-password")).status_code == 200


async def test_invite_works_only_once(client):
    admin = await register(client)
    token = (await invite_user(client, admin, "sam@acme.com"))["invite_token"]

    assert (await accept_invite(client, token)).status_code == 200
    second = await accept_invite(client, token, "another-password")
    assert second.status_code == 400
    assert (await login(client, "sam@acme.com", "another-password")).status_code == 401


async def test_parallel_accepts_only_one_wins(client):
    admin = await register(client)
    token = (await invite_user(client, admin, "sam@acme.com"))["invite_token"]

    responses = await asyncio.gather(
        *[accept_invite(client, token, f"password-{n}") for n in range(5)]
    )
    assert sorted(r.status_code for r in responses) == [200, 400, 400, 400, 400]


async def test_wrong_and_expired_invites_are_rejected(client, session):
    admin = await register(client)
    token = (await invite_user(client, admin, "sam@acme.com"))["invite_token"]

    assert (await accept_invite(client, "not-a-real-token")).status_code == 400

    user = await session.scalar(select(User).where(User.email == "sam@acme.com"))
    user.invite_expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    await session.commit()
    assert (await accept_invite(client, token)).status_code == 400


async def test_only_the_hash_of_the_token_is_stored(client, session):
    admin = await register(client)
    token = (await invite_user(client, admin, "sam@acme.com"))["invite_token"]

    user = await session.scalar(select(User).where(User.email == "sam@acme.com"))
    assert user.invite_token_hash != token
    assert user.password_hash is None


async def test_new_invite_cancels_the_old_one(client):
    admin = await register(client)
    invite = await invite_user(client, admin, "sam@acme.com")

    response = await client.post(
        f"/users/{invite['user']['id']}/invite", headers=auth(admin)
    )
    assert response.status_code == 200

    assert (await accept_invite(client, invite["invite_token"])).status_code == 400
    new_token = await invite_token_for(client, "sam@acme.com")
    assert (await accept_invite(client, new_token)).status_code == 200


async def test_who_can_reissue_an_invite(client):
    admin = await register(client)
    employee = await create_user(client, admin, "emp@acme.com")
    pending = await invite_user(client, admin, "sam@acme.com")
    globex = await register(client, slug="globex", email="admin@globex.com")
    url = f"/users/{pending['user']['id']}/invite"

    assert (await client.post(url, headers=auth(employee))).status_code == 403
    assert (await client.post(url, headers=auth(globex))).status_code == 404

    # An active user cannot be re-invited: that would let an admin take over the account.
    me = await client.get("/me", headers=auth(employee))
    active = await client.post(f"/users/{me.json()['id']}/invite", headers=auth(admin))
    assert active.status_code == 409


async def change_password(client, tokens, current, new):
    return await client.post(
        "/me/password",
        headers=auth(tokens),
        json={"current_password": current, "new_password": new},
    )


async def test_changing_password_ends_old_sessions(client):
    admin = await register(client)
    old = await create_user(client, admin, "sam@acme.com")

    response = await change_password(client, old, "password123", "a-new-password")
    assert response.status_code == 200
    new = response.json()

    # tokens from before the change are dead
    assert (await client.get("/me", headers=auth(old))).status_code == 401
    refresh = await client.post(
        "/auth/refresh", json={"refresh_token": old["refresh_token"]}
    )
    assert refresh.status_code == 401
    # the new ones work, and only the new password logs in
    assert (await client.get("/me", headers=auth(new))).status_code == 200
    assert (await login(client, "sam@acme.com", "password123")).status_code == 401
    assert (await login(client, "sam@acme.com", "a-new-password")).status_code == 200


async def test_change_password_checks_the_input(client):
    admin = await register(client)

    wrong = await change_password(client, admin, "not-my-password", "a-new-password")
    assert wrong.status_code == 400
    short = await change_password(client, admin, "password123", "short")
    assert short.status_code == 422
    # nothing changed, so the session still works
    assert (await client.get("/me", headers=auth(admin))).status_code == 200
