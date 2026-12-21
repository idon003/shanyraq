from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_session
from app.deps import require_role
from app.models import Role, User
from app.repositories import DepartmentRepository
from app.schemas import WorkloadOut

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/workload", response_model=list[WorkloadOut])
async def workload(
    user: User = Depends(require_role(Role.admin, Role.manager)),
    session: AsyncSession = Depends(get_session),
):
    """Admins see every department, managers only their own."""
    departments = DepartmentRepository(session, user.tenant_id)
    if user.role == Role.admin:
        return await departments.workload()
    if user.department_id is None:
        return []
    return await departments.workload(user.department_id)
