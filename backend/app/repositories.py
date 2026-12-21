from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import Base
from app.models import (
    AuditLog,
    Comment,
    DeliveryStatus,
    Department,
    Notification,
    Request,
    Role,
    Status,
    User,
)
from app.permissions import visible_requests
from app.workflow import OPEN_STATUSES, is_overdue


class TenantRepository:
    """Data access for one company.

    Every query goes through this class and is filtered by tenant_id,
    so one company can never read or change another company's rows.
    """

    model: type[Base]

    def __init__(self, session: AsyncSession, tenant_id: int):
        self.session = session
        self.tenant_id = tenant_id

    async def get(self, id: int):
        query = select(self.model).where(
            self.model.id == id, self.model.tenant_id == self.tenant_id
        )
        return await self.session.scalar(query)

    async def list(self):
        query = (
            select(self.model)
            .where(self.model.tenant_id == self.tenant_id)
            .order_by(self.model.id)
        )
        result = await self.session.scalars(query)
        return list(result)

    def add(self, **fields):
        obj = self.model(tenant_id=self.tenant_id, **fields)
        self.session.add(obj)
        return obj


class DepartmentRepository(TenantRepository):
    model = Department

    async def workload(self, department_id: int | None = None):
        """Request counts and average resolution time per department, in one query."""
        done = Request.status == Status.done
        seconds = func.extract("epoch", Request.completed_at - Request.created_at)
        query = (
            select(
                Department.id.label("department_id"),
                Department.name,
                func.count(Request.id)
                .filter(Request.status.in_(OPEN_STATUSES))
                .label("open"),
                func.count(Request.id).filter(is_overdue()).label("overdue"),
                func.count(Request.id).filter(done).label("done"),
                (func.avg(seconds).filter(done) / 3600).label("avg_resolution_hours"),
            )
            # outer join, so departments with no requests are listed too
            .outerjoin(
                Request,
                and_(
                    Request.department_id == Department.id,
                    Request.tenant_id == self.tenant_id,
                ),
            )
            .where(Department.tenant_id == self.tenant_id)
            .group_by(Department.id)
            .order_by(Department.id)
        )
        if department_id is not None:
            query = query.where(Department.id == department_id)
        return list(await self.session.execute(query))


class UserRepository(TenantRepository):
    model = User

    async def get_by_email(self, email: str):
        query = select(User).where(
            User.email == email, User.tenant_id == self.tenant_id
        )
        return await self.session.scalar(query)

    async def managers_of(self, department_id: int):
        query = select(User).where(
            User.tenant_id == self.tenant_id,
            User.department_id == department_id,
            User.role == Role.manager,
        )
        return list(await self.session.scalars(query))


class RequestRepository(TenantRepository):
    model = Request

    async def get_visible(self, id: int, user: User, lock=False):
        """Get a request, but only if this user is allowed to see it.

        With lock=True the row is locked until the transaction ends
        (SELECT ... FOR UPDATE). Anyone else trying to change the same request
        waits, then sees the new state. Use it when you are about to change it.
        """
        query = select(Request).where(
            Request.id == id,
            Request.tenant_id == self.tenant_id,
            visible_requests(user),
        )
        if lock:
            query = query.with_for_update()
        return await self.session.scalar(query)

    async def list_visible(
        self,
        user: User,
        status=None,
        department_id=None,
        overdue=False,
        limit=20,
        offset=0,
        assignee_id=None,
    ):
        """Return one page of visible requests (newest first) and the total count."""
        conditions = [Request.tenant_id == self.tenant_id, visible_requests(user)]
        if status is not None:
            conditions.append(Request.status == status)
        if department_id is not None:
            conditions.append(Request.department_id == department_id)
        if overdue:
            conditions.append(is_overdue())
        if assignee_id is not None:
            conditions.append(Request.assignee_id == assignee_id)

        total = await self.session.scalar(
            select(func.count()).select_from(Request).where(*conditions)
        )
        query = (
            select(Request)
            .where(*conditions)
            .order_by(Request.id.desc())
            .limit(limit)
            .offset(offset)
        )
        items = list(await self.session.scalars(query))
        return items, total


class CommentRepository(TenantRepository):
    model = Comment

    async def list_for_request(self, request_id: int):
        query = (
            select(Comment)
            .where(Comment.request_id == request_id, Comment.tenant_id == self.tenant_id)
            .order_by(Comment.id)
        )
        return list(await self.session.scalars(query))


class AuditRepository(TenantRepository):
    """Only adds and reads entries. There is deliberately no way to edit or delete one."""

    model = AuditLog

    def record(self, actor, action, entity_type, entity_id, before=None, after=None):
        """Add an entry to the current transaction. It is saved by the caller's commit,
        together with the change it describes."""
        return self.add(
            actor_id=actor.id if actor else None,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            before=before,
            after=after,
        )

    async def list_for(self, entity_type: str, entity_id: int):
        query = (
            select(AuditLog)
            .where(
                AuditLog.tenant_id == self.tenant_id,
                AuditLog.entity_type == entity_type,
                AuditLog.entity_id == entity_id,
            )
            .order_by(AuditLog.id)
        )
        return list(await self.session.scalars(query))


class NotificationRepository(TenantRepository):
    model = Notification

    async def list_failed(self):
        query = (
            select(Notification)
            .where(
                Notification.tenant_id == self.tenant_id,
                Notification.status == DeliveryStatus.failed,
            )
            .order_by(Notification.id.desc())
        )
        return list(await self.session.scalars(query))
