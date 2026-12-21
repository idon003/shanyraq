import asyncio
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.email import send_email
from app.models import DeliveryStatus, Notification, User

MAX_ATTEMPTS = 5
FIRST_RETRY_SECONDS = 30  # then 60, 120, 240


def notify(session: AsyncSession, recipient: User, kind: str, subject: str, body: str):
    """Queue an email in the current transaction. The caller's commit saves it."""
    if recipient.is_disabled:
        return
    # Someone who has not accepted their invite can only be sent the invite.
    if kind != "invite" and not recipient.is_active:
        return
    session.add(
        Notification(
            tenant_id=recipient.tenant_id,
            user_id=recipient.id,
            kind=kind,
            subject=subject,
            body=body,
        )
    )


async def cancel_pending(session: AsyncSession, user: User, kind: str | None = None):
    """Drop emails to this user that have not been sent yet."""
    conditions = [
        Notification.user_id == user.id,
        Notification.status == DeliveryStatus.pending,
    ]
    if kind is not None:
        conditions.append(Notification.kind == kind)
    await session.execute(
        update(Notification)
        .where(*conditions)
        .values(status=DeliveryStatus.cancelled, body="")
    )


async def deliver_pending(session: AsyncSession, limit: int = 50) -> int:
    """Send due notifications one by one. Returns how many were sent.

    Each row is locked while it is sent, and other workers skip locked rows, so
    two workers never send the same email at the same time. If a worker dies
    after sending but before committing, that one email is sent again later
    ("at least once" delivery).
    """
    sent = 0
    for _ in range(limit):
        notification = await session.scalar(
            select(Notification)
            .where(
                Notification.status == DeliveryStatus.pending,
                Notification.next_attempt_at <= func.now(),
            )
            .order_by(Notification.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if notification is None:
            break

        recipient = await session.get(User, notification.user_id)
        notification.attempts += 1
        now = datetime.now(timezone.utc)
        try:
            # send_email blocks, so run it in a thread
            await asyncio.to_thread(
                send_email, recipient.email, notification.subject, notification.body
            )
        except Exception as error:
            notification.last_error = str(error)[:500]
            if notification.attempts >= MAX_ATTEMPTS:
                notification.status = DeliveryStatus.failed
            else:
                delay = FIRST_RETRY_SECONDS * 2 ** (notification.attempts - 1)
                notification.next_attempt_at = now + timedelta(seconds=delay)
        else:
            notification.status = DeliveryStatus.sent
            notification.sent_at = now
            sent += 1

        # An invite contains a secret token. Do not keep it once we are done.
        if notification.kind == "invite" and notification.status != DeliveryStatus.pending:
            notification.body = ""
        await session.commit()
    return sent
