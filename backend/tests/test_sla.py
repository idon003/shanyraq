import asyncio
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog, Notification, Request, User
from app.sla import escalate_overdue
from tests.helpers import assign, auth, create_request, set_status


async def make_overdue(session, *request_ids):
    await session.execute(
        update(Request)
        .where(Request.id.in_(request_ids))
        .values(sla_due_at=datetime.now(timezone.utc) - timedelta(hours=1))
    )
    await session.commit()


async def escalation_emails(session):
    query = (
        select(User.email)
        .join(Notification, Notification.user_id == User.id)
        .where(Notification.kind == "escalated")
        .order_by(User.email)
    )
    return list(await session.scalars(query))


def hours_until(value: str) -> float:
    due = datetime.fromisoformat(value)
    return (due - datetime.now(timezone.utc)).total_seconds() / 3600


async def test_deadline_depends_on_department_and_priority(client, company):
    admin = auth(company["people"]["admin"])
    updated = await client.patch(
        f"/departments/{company['it']}", headers=admin, json={"sla_hours": 10}
    )
    assert updated.status_code == 200

    for priority, hours in [("low", 20), ("normal", 10), ("high", 5)]:
        response = await client.post(
            "/requests",
            headers=auth(company["people"]["alice"]),
            json={"title": "x", "department_id": company["it"], "priority": priority},
        )
        assert abs(hours_until(response.json()["sla_due_at"]) - hours) < 0.1


async def test_only_admin_can_change_the_deadline(client, company):
    response = await client.patch(
        f"/departments/{company['it']}",
        headers=auth(company["people"]["it_manager"]),
        json={"sla_hours": 1},
    )
    assert response.status_code == 403


async def test_overdue_request_is_escalated_once(client, company, session):
    request_id = await create_request(client, company)
    await assign(client, company, request_id)
    await make_overdue(session, request_id)

    assert await escalate_overdue(session) == 1
    assert await escalate_overdue(session) == 0

    assert await escalation_emails(session) == ["agent@acme.com", "itm@acme.com"]
    entry = await session.scalar(
        select(AuditLog).where(AuditLog.action == "request.escalated")
    )
    assert entry.actor_id is None and entry.entity_id == request_id

    admin = auth(company["people"]["admin"])
    saved = await client.get(f"/requests/{request_id}", headers=admin)
    assert saved.json()["escalated_at"] is not None
    history = await client.get(f"/requests/{request_id}/history", headers=admin)
    assert history.json()[-1]["action"] == "request.escalated"


async def test_only_open_and_late_requests_are_escalated(client, company, session):
    await create_request(client, company, title="on time")
    finished = await create_request(client, company, title="finished")
    await set_status(client, company, finished, "rejected", by="it_manager")
    await make_overdue(session, finished)

    assert await escalate_overdue(session) == 0


async def test_overdue_filter(client, company, session):
    late = await create_request(client, company, title="late")
    await create_request(client, company, title="on time")
    await make_overdue(session, late)

    response = await client.get(
        "/requests?overdue=true", headers=auth(company["people"]["admin"])
    )
    assert [item["id"] for item in response.json()["items"]] == [late]


async def test_admins_are_told_when_a_department_has_no_manager(client, company, session):
    admin = auth(company["people"]["admin"])
    legal = await client.post("/departments", headers=admin, json={"name": "Legal"})
    company["legal"] = legal.json()["id"]
    request_id = await create_request(client, company, department="legal")
    await make_overdue(session, request_id)

    await escalate_overdue(session)

    assert await escalation_emails(session) == ["admin@acme.com"]


async def test_two_workers_escalate_each_request_once(client, company, session):
    ids = [await create_request(client, company, title=f"r{n}") for n in range(6)]
    await make_overdue(session, *ids)

    async def worker():
        async with AsyncSession(client.engine, expire_on_commit=False) as own_session:
            return await escalate_overdue(own_session)

    totals = await asyncio.gather(worker(), worker())

    assert sum(totals) == 6
    entries = await session.scalars(
        select(AuditLog.entity_id).where(AuditLog.action == "request.escalated")
    )
    assert sorted(entries) == sorted(ids)
