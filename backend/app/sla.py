from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Department, Priority, Request, Role
from app.notifications import notify
from app.repositories import AuditRepository, UserRepository
from app.workflow import is_overdue

# The department sets the normal time, the priority scales it.
PRIORITY_FACTOR = {Priority.low: 2, Priority.normal: 1, Priority.high: 0.5}


def due_date(department: Department, priority: Priority) -> datetime:
    hours = department.sla_hours * PRIORITY_FACTOR[priority]
    return datetime.now(timezone.utc) + timedelta(hours=hours)


async def escalate_overdue(session: AsyncSession, limit: int = 100) -> int:
    """Escalate overdue requests, each one only once. Returns how many."""
    escalated = 0
    for _ in range(limit):
        # A system job, so it looks across all companies. Rows being changed
        # right now are skipped and picked up on the next run.
        request = await session.scalar(
            select(Request)
            .where(is_overdue(), Request.escalated_at.is_(None))
            .order_by(Request.sla_due_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if request is None:
            break

        request.escalated_at = datetime.now(timezone.utc)
        AuditRepository(session, request.tenant_id).record(
            None,
            "request.escalated",
            "request",
            request.id,
            after={"sla_due_at": request.sla_due_at.isoformat()},
        )
        await _notify_escalation(session, request)
        await session.commit()
        escalated += 1
    return escalated


async def _notify_escalation(session: AsyncSession, request: Request):
    users = UserRepository(session, request.tenant_id)
    recipients = [u for u in await users.managers_of(request.department_id) if u.is_active]
    if not recipients:  # nobody runs the department, so tell the admins
        recipients = [u for u in await users.list() if u.role == Role.admin]
    if request.assignee_id is not None:
        assignee = await users.get(request.assignee_id)
        if assignee not in recipients:
            recipients.append(assignee)

    for user in recipients:
        notify(
            session,
            user,
            "escalated",
            f"Overdue: request #{request.id}: {request.title}",
            f"This request passed its deadline and is still {request.status.value}.",
        )
