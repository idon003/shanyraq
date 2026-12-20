import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models import AuditLog
from app.repositories import AuditRepository
from tests.helpers import (
    assign,
    auth,
    create_request,
    create_user,
    register,
    set_status,
    user_id,
)


async def history(client, company, request_id, who="admin"):
    response = await client.get(
        f"/requests/{request_id}/history", headers=auth(company["people"][who])
    )
    assert response.status_code == 200
    return response.json()


async def test_history_records_every_step_of_a_request(client, company):
    request_id = await create_request(client, company)
    await assign(client, company, request_id)
    await set_status(client, company, request_id, "in_progress", by="it_agent")
    await set_status(client, company, request_id, "done", by="it_agent")

    entries = await history(client, company, request_id)

    assert [e["action"] for e in entries] == [
        "request.created",
        "request.assigned",
        "request.status_changed",
        "request.status_changed",
    ]
    assert [e["actor_id"] for e in entries] == [
        company["ids"]["alice"],
        company["ids"]["it_manager"],
        company["ids"]["it_agent"],
        company["ids"]["it_agent"],
    ]

    created, assigned, started, finished = entries
    assert created["before"] is None
    assert created["after"]["status"] == "submitted"
    assert assigned["before"] == {"status": "submitted", "assignee_id": None}
    assert assigned["after"] == {
        "status": "assigned",
        "assignee_id": company["ids"]["it_agent"],
    }
    assert started["before"] == {"status": "assigned"}
    assert started["after"] == {"status": "in_progress"}
    assert finished["after"] == {"status": "done"}


async def test_rejected_changes_are_not_recorded(client, company):
    request_id = await create_request(client, company)

    # Not allowed (403) and not a valid move (409): nothing happened, so nothing is logged.
    await set_status(client, company, request_id, "in_progress", by="alice")
    await set_status(client, company, request_id, "done", by="it_manager")

    entries = await history(client, company, request_id)
    assert [e["action"] for e in entries] == ["request.created"]


async def test_creating_a_user_is_recorded(client, session):
    admin = await register(client)
    await create_user(client, admin, "sam@acme.com", role="manager")

    entry = await session.scalar(select(AuditLog).where(AuditLog.action == "user.created"))
    assert entry.entity_type == "user"
    assert entry.actor_id == await user_id(client, admin)
    assert entry.after["email"] == "sam@acme.com"
    assert entry.after["role"] == "manager"


async def test_history_follows_the_same_visibility_as_the_request(client, company):
    request_id = await create_request(client, company)

    for who in ("alice", "it_manager", "admin"):
        await history(client, company, request_id, who=who)

    for who in ("bob", "hr_manager"):
        response = await client.get(
            f"/requests/{request_id}/history", headers=auth(company["people"][who])
        )
        assert response.status_code == 404

    globex = await register(client, slug="globex", email="admin@globex.com")
    response = await client.get(f"/requests/{request_id}/history", headers=auth(globex))
    assert response.status_code == 404


def audit_insert_that_fails(self, actor, action, entity_type, entity_id, before=None, after=None):
    """Stands in for an audit write that breaks: it points at a user that does not exist."""
    return self.add(
        actor_id=999_999, action=action, entity_type=entity_type, entity_id=entity_id
    )


async def test_failed_audit_write_rolls_back_the_change(client, company, monkeypatch):
    request_id = await create_request(client, company)
    monkeypatch.setattr(AuditRepository, "record", audit_insert_that_fails)

    with pytest.raises(IntegrityError):
        await assign(client, company, request_id)

    monkeypatch.undo()
    saved = await client.get(
        f"/requests/{request_id}", headers=auth(company["people"]["admin"])
    )
    assert saved.json()["status"] == "submitted"
    assert saved.json()["assignee_id"] is None
    assert [e["action"] for e in await history(client, company, request_id)] == [
        "request.created"
    ]


async def test_failed_audit_write_means_no_request_is_created(client, company, monkeypatch):
    monkeypatch.setattr(AuditRepository, "record", audit_insert_that_fails)

    with pytest.raises(IntegrityError):
        await create_request(client, company)

    monkeypatch.undo()
    response = await client.get("/requests", headers=auth(company["people"]["admin"]))
    assert response.json()["total"] == 0
