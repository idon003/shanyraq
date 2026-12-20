from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.db.session import get_session
from app.deps import get_current_user, require_role
from app.models import Role, User
from app.repositories import AuditRepository, DepartmentRepository, UserRepository
from app.schemas import UserIn, UserOut

router = APIRouter(tags=["users"])


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(get_current_user)):
    return user


@router.get("/users", response_model=list[UserOut])
async def list_users(
    user: User = Depends(require_role(Role.admin)),
    session: AsyncSession = Depends(get_session),
):
    return await UserRepository(session, user.tenant_id).list()


@router.post("/users", response_model=UserOut, status_code=201)
async def create_user(
    body: UserIn,
    admin: User = Depends(require_role(Role.admin)),
    session: AsyncSession = Depends(get_session),
):
    if body.department_id is not None:
        department = await DepartmentRepository(session, admin.tenant_id).get(
            body.department_id
        )
        if department is None:
            raise HTTPException(status_code=404, detail="Department not found")

    user = UserRepository(session, admin.tenant_id).add(
        email=body.email,
        full_name=body.full_name,
        password_hash=hash_password(body.password),
        role=body.role,
        department_id=body.department_id,
    )
    try:
        await session.flush()  # gives the new user its id, fails if the email is taken
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Email is already used")

    AuditRepository(session, admin.tenant_id).record(
        admin,
        "user.created",
        "user",
        user.id,
        after={
            "email": user.email,
            "role": user.role.value,
            "department_id": user.department_id,
        },
    )
    await session.commit()
    return user
