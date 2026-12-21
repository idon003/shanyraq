import asyncio
import time
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import DeliveryStatus, Notification, User
from app.notifications import MAX_ATTEMPTS, deliver_pending
from app.repositories import AuditRepository
from tests.helpers import (
    assign,
    auth,
    create_request,
    invite_user,
    register,
    set_status,
)
from tests.test_audit import audit_insert_that_fails


@pytest.fixture
def mailbox(monkeypatch):
    """Collects emails instead of sending them."""
    emails = []
    monkeypatch.setattr(
        "app.notifications.send_email",
        lambda to, subject, body: emails.append((to, subject, body)),
    )
    return emails


@pytest.fixture
def broken_mail_server(monkeypatch):
    def fail(to, subject, body):
        raise ConnectionError("mail server is down")

    monkeypatch.setattr("app.notifications.send_email", fail)


async def empty_the_outbox(session):
    """Mark what the company fixture queued (invites) as already handled."""
    await session.execute(update(Notification).values(status=DeliveryStatus.sent))
    await session.commit()


async def pending(session):
    query = (
        select(Notification.kind, User.email)
        .join(User, User.id == Notification.user_id)
        .where(Notification.status == DeliveryStatus.pending)
        .order_by(Notification.id)
    )
    return [tuple(row) for row in await session.execute(query)]


async def test_the_right_people_are_notified(client, company, session):
    await empty_the_outbox(session)

    request_id = await create_request(client, company, who="alice")
    assert await pending(session) == [("request_created", "itm@acme.com")]
    await empty_the_outbox(session)

    await assign(client, company, request_id)
    assert await pending(session) == [("request_assigned", "agent@acme.com")]
    await empty_the_outbox(session)

    await set_status(client, company, request_id, "in_progress", by="it_agent")
    assert await pending(session) == [("status_changed", "alice@acme.com")]


async def test_you_are_not_notified_about_your_own_actions(client, company, session):
    request_id = await create_request(client, company, who="alice")
    await empty_the_outbox(session)

    await set_status(client, company, request_id, "cancelled", by="alice")
    assert await pending(session) == []


async def test_delivery_sends_once(client, company, session, mailbox):
    await empty_the_outbox(session)
    await create_request(client, company)

    assert await deliver_pending(session) == 1
    assert await deliver_pending(session) == 0  # running again sends nothing

    assert [to for to, _, _ in mailbox] == ["itm@acme.com"]
    saved = await session.scalar(
        select(Notification).order_by(Notification.id.desc()).limit(1)
    )
    assert saved.status == DeliveryStatus.sent
    assert saved.attempts == 1 and saved.sent_at is not None


async def test_two_workers_do_not_send_the_same_email(client, company, session, monkeypatch):
    await empty_the_outbox(session)
    for number in range(4):
        await create_request(client, company, title=f"Request {number}")

    sent = []

    def slow_send(to, subject, body):
        time.sleep(0.05)  # keep the row locked long enough for the other worker
        sent.append(subject)

    monkeypatch.setattr("app.notifications.send_email", slow_send)

    async def worker():
        async with AsyncSession(client.engine, expire_on_commit=False) as own_session:
            return await deliver_pending(own_session)

    totals = await asyncio.gather(worker(), worker())

    assert sum(totals) == 4
    assert len(sent) == len(set(sent)) == 4


async def test_failed_delivery_is_retried_later_then_given_up(
    client, company, session, broken_mail_server
):
    await empty_the_outbox(session)
    await create_request(client, company)

    assert await deliver_pending(session) == 0
    notification = await session.scalar(
        select(Notification).where(Notification.status == DeliveryStatus.pending)
    )
    assert notification.attempts == 1
    assert "mail server is down" in notification.last_error
    assert notification.next_attempt_at > datetime.now(timezone.utc)

    # not due yet, so it is left alone
    await deliver_pending(session)
    assert notification.attempts == 1

    for _ in range(MAX_ATTEMPTS - 1):
        notification.next_attempt_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        await session.commit()
        await deliver_pending(session)

    assert notification.status == DeliveryStatus.failed
    assert notification.attempts == MAX_ATTEMPTS


async def test_admin_can_see_failed_deliveries(
    client, company, session, broken_mail_server
):
    await empty_the_outbox(session)
    await create_request(client, company)
    await session.execute(
        update(Notification)
        .where(Notification.status == DeliveryStatus.pending)
        .values(attempts=MAX_ATTEMPTS - 1)
    )
    await session.commit()
    await deliver_pending(session)
    globex = await register(client, slug="globex", email="admin@globex.com")

    async def failed(tokens):
        return await client.get("/notifications/failed", headers=auth(tokens))

    mine = await failed(company["people"]["admin"])
    assert [n["kind"] for n in mine.json()] == ["request_created"]
    assert "body" not in mine.json()[0]
    assert (await failed(globex)).json() == []
    assert (await failed(company["people"]["alice"])).status_code == 403


async def test_no_email_if_the_change_is_rolled_back(
    client, company, session, monkeypatch
):
    await empty_the_outbox(session)
    monkeypatch.setattr(AuditRepository, "record", audit_insert_that_fails)

    with pytest.raises(IntegrityError):
        await create_request(client, company)

    assert await pending(session) == []


async def test_invite_email_is_wiped_after_sending(client, session, mailbox):
    admin = await register(client)
    token = (await invite_user(client, admin, "sam@acme.com"))["invite_token"]

    await deliver_pending(session)

    assert token in mailbox[0][2]
    stored = await session.scalar(select(Notification.body))
    assert stored == ""


async def test_new_invite_replaces_the_unsent_one(client, session, mailbox):
    admin = await register(client)
    invite = await invite_user(client, admin, "sam@acme.com")

    await client.post(f"/users/{invite['user']['id']}/invite", headers=auth(admin))
    await deliver_pending(session)

    assert len(mailbox) == 1  # only the new token is emailed
    assert invite["invite_token"] not in mailbox[0][2]
