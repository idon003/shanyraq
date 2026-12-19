from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_session
from app.deps import get_current_user, require_role
from app.models import Role, User
from app.repositories import DepartmentRepository
from app.schemas import DepartmentIn, DepartmentOut

router = APIRouter(prefix="/departments", tags=["departments"])


@router.get("", response_model=list[DepartmentOut])
async def list_departments(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    return await DepartmentRepository(session, user.tenant_id).list()


@router.post("", response_model=DepartmentOut, status_code=201)
async def create_department(
    body: DepartmentIn,
    user: User = Depends(require_role(Role.admin)),
    session: AsyncSession = Depends(get_session),
):
    department = DepartmentRepository(session, user.tenant_id).add(name=body.name)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Department already exists")
    return department
