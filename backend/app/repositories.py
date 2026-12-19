from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import Base
from app.models import Department, Request, User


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


class UserRepository(TenantRepository):
    model = User

    async def get_by_email(self, email: str):
        query = select(User).where(
            User.email == email, User.tenant_id == self.tenant_id
        )
        return await self.session.scalar(query)


class RequestRepository(TenantRepository):
    model = Request
