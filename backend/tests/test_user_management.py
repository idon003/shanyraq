import asyncio

from sqlalchemy import select

from app.models import AuditLog, Notification
from tests.helpers import (
    accept_invite,
    assign,
    auth,
    create_request,
    create_user,
    invite_user,
    register,
    set_status,
    user_id,
)


async def update_user(client, tokens, target_id, **changes):
    return await client.patch(f"/users/{target_id}", headers=auth(tokens), json=changes)


async def login(client, email):
    return await client.post(
        "/auth/login",
        json={"company_slug": "acme", "email": email, "password": "password123"},
    )


async def test_disabled_user_is_locked_out(client, company):
    admin, alice = company["people"]["admin"], company["people"]["alice"]

    response = await update_user(
        client, admin, company["ids"]["alice"], is_disabled=True
    )
    assert response.status_code == 200
    assert response.json()["is_disabled"] is True

    assert (await client.get("/me", headers=auth(alice))).status_code == 401
    refresh = await client.post(
        "/auth/refresh", json={"refresh_token": alice["refresh_token"]}
    )
    assert refresh.status_code == 401
    assert (await login(client, "alice@acme.com")).status_code == 401


async def test_enabling_again_allows_login_but_old_tokens_stay_dead(client, company):
    admin, alice = company["people"]["admin"], company["people"]["alice"]
    alice_id = company["ids"]["alice"]
    await update_user(client, admin, alice_id, is_disabled=True)
    await update_user(client, admin, alice_id, is_disabled=False)

    assert (await login(client, "alice@acme.com")).status_code == 200
    assert (await client.get("/me", headers=auth(alice))).status_code == 401


async def test_disabling_cancels_a_pending_invite(client):
    admin = await register(client)
    invite = await invite_user(client, admin, "sam@acme.com")
    sam = invite["user"]["id"]
    await update_user(client, admin, sam, is_disabled=True)

    assert (await accept_invite(client, invite["invite_token"])).status_code == 400
    again = await client.post(f"/users/{sam}/invite", headers=auth(admin))
    assert again.status_code == 409


async def test_disabled_active_user_cannot_be_reinvited(client, company):
    """A new invite would let an admin set the password of an existing account."""
    admin, alice_id = company["people"]["admin"], company["ids"]["alice"]
    await update_user(client, admin, alice_id, is_disabled=True)

    response = await client.post(f"/users/{alice_id}/invite", headers=auth(admin))
    assert response.status_code == 409


async def test_disabled_user_gets_no_email_and_no_work(client, company, session):
    admin = company["people"]["admin"]
    await update_user(client, admin, company["ids"]["it_agent"], is_disabled=True)
    request_id = await create_request(client, company)

    assert (await assign(client, company, request_id)).status_code == 400

    await update_user(client, admin, company["ids"]["it_manager"], is_disabled=True)
    before = len(list(await session.scalars(select(Notification))))
    await create_request(client, company)
    assert len(list(await session.scalars(select(Notification)))) == before


async def test_role_change_takes_effect_at_once(client, company):
    admin, bob = company["people"]["admin"], company["people"]["bob"]
    assert (await client.get("/users", headers=auth(bob))).status_code == 403

    await update_user(client, admin, company["ids"]["bob"], role="admin")

    assert (await client.get("/users", headers=auth(bob))).status_code == 200


async def test_department_can_be_changed_and_removed(client, company, session):
    admin, bob = company["people"]["admin"], company["ids"]["bob"]

    moved = await update_user(client, admin, bob, department_id=company["hr"])
    assert moved.json()["department_id"] == company["hr"]
    removed = await update_user(client, admin, bob, department_id=None)
    assert removed.json()["department_id"] is None
    assert removed.json()["role"] == "employee"  # fields not sent are kept

    entry = await session.scalar(
        select(AuditLog)
        .where(AuditLog.action == "user.updated")
        .order_by(AuditLog.id.desc())
        .limit(1)
    )
    assert entry.before == {"department_id": company["hr"]}
    assert entry.after == {"department_id": None}


async def test_who_can_update_users(client, company):
    admin = company["people"]["admin"]
    bob = company["ids"]["bob"]
    manager = company["people"]["it_manager"]
    assert (await update_user(client, manager, bob, role="admin")).status_code == 403

    globex = await register(client, slug="globex", email="admin@globex.com")
    assert (await update_user(client, globex, bob, is_disabled=True)).status_code == 404

    globex_dept = await client.post(
        "/departments", headers=auth(globex), json={"name": "IT"}
    )
    foreign = await update_user(
        client, admin, bob, department_id=globex_dept.json()["id"]
    )
    assert foreign.status_code == 404


async def test_admin_cannot_disable_or_demote_themselves(client):
    admin = await register(client)
    me = await user_id(client, admin)

    assert (await update_user(client, admin, me, is_disabled=True)).status_code == 409
    assert (await update_user(client, admin, me, role="employee")).status_code == 409


async def test_two_admins_cannot_disable_each_other_at_once(client):
    first = await register(client)
    second = await create_user(client, first, "second@acme.com", role="admin")
    first_id = await user_id(client, first)
    second_id = await user_id(client, second)

    responses = await asyncio.gather(
        update_user(client, first, second_id, is_disabled=True),
        update_user(client, second, first_id, is_disabled=True),
    )

    codes = sorted(r.status_code for r in responses)
    assert codes[0] == 200 and codes[1] in (401, 403)


async def second_agent(client, company, email="agent2@acme.com"):
    admin = company["people"]["admin"]
    tokens = await create_user(client, admin, email, "employee", company["it"])
    return tokens, await user_id(client, tokens)


async def reassign(client, company, request_id, to, current, by="it_manager"):
    return await client.post(
        f"/requests/{request_id}/reassign",
        headers=auth(company["people"][by]),
        json={"assignee_id": to, "current_assignee_id": current},
    )


async def test_reassign_a_started_request(client, company):
    tokens, new_id = await second_agent(client, company)
    old_id = company["ids"]["it_agent"]
    request_id = await create_request(client, company)
    await assign(client, company, request_id)
    await set_status(client, company, request_id, "in_progress", by="it_agent")

    response = await reassign(client, company, request_id, new_id, old_id)

    assert response.status_code == 200
    assert response.json()["assignee_id"] == new_id
    assert response.json()["status"] == "assigned"
    old = await client.get(
        f"/requests/{request_id}", headers=auth(company["people"]["it_agent"])
    )
    assert old.status_code == 404  # no longer theirs
    history = await client.get(
        f"/requests/{request_id}/history", headers=auth(tokens)
    )
    assert history.json()[-1]["action"] == "request.reassigned"


async def test_reassign_rules(client, company):
    _, new_id = await second_agent(client, company)
    old_id = company["ids"]["it_agent"]
    request_id = await create_request(client, company)

    # not assigned yet
    early = await reassign(client, company, request_id, new_id, old_id)
    assert early.status_code == 409

    await assign(client, company, request_id)
    same = await reassign(client, company, request_id, old_id, old_id)
    assert same.status_code == 400
    by_creator = await reassign(client, company, request_id, new_id, old_id, "alice")
    assert by_creator.status_code == 403
    other_dept = await reassign(
        client, company, request_id, company["ids"]["hr_manager"], old_id
    )
    assert other_dept.status_code == 400


async def test_parallel_reassigns_only_one_wins(client, company):
    _, second = await second_agent(client, company)
    _, third = await second_agent(client, company, "agent3@acme.com")
    old_id = company["ids"]["it_agent"]
    request_id = await create_request(client, company)
    await assign(client, company, request_id)

    responses = await asyncio.gather(
        *[
            reassign(client, company, request_id, to, old_id)
            for to in [second, third] * 3
        ]
    )

    assert sorted(r.status_code for r in responses) == [200] + [409] * 5


async def test_filter_by_assignee(client, company):
    request_id = await create_request(client, company)
    await create_request(client, company, title="unassigned")
    await assign(client, company, request_id)

    response = await client.get(
        f"/requests?assignee_id={company['ids']['it_agent']}",
        headers=auth(company["people"]["admin"]),
    )
    assert [r["id"] for r in response.json()["items"]] == [request_id]
