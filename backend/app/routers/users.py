from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import hash_password, new_invite_token, verify_password
from app.db.session import get_session
from app.deps import get_current_user, require_role
from app.models import Role, User
from app.repositories import AuditRepository, DepartmentRepository, UserRepository
from app.routers.auth import make_tokens
from app.schemas import ChangePasswordIn, InviteOut, TokenOut, UserIn, UserOut

router = APIRouter(tags=["users"])


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(get_current_user)):
    return user


@router.post("/me/password", response_model=TokenOut)
async def change_password(
    body: ChangePasswordIn,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Change your own password. All earlier tokens stop working."""
    await session.refresh(user, with_for_update=True)
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is wrong")

    user.password_hash = hash_password(body.new_password)
    user.token_version += 1
    AuditRepository(session, user.tenant_id).record(
        user, "user.password_changed", "user", user.id
    )
    await session.commit()
    return make_tokens(user)  # so the caller stays logged in


def issue_invite(user: User) -> str:
    """Give the user a new invite token. Any earlier one stops working."""
    token, user.invite_token_hash = new_invite_token()
    user.invite_expires_at = datetime.now(timezone.utc) + timedelta(
        days=settings.invite_expire_days
    )
    return token


def invite_response(user: User, token: str) -> InviteOut:
    return InviteOut(
        user=UserOut.model_validate(user),
        invite_token=token,
        expires_at=user.invite_expires_at,
    )


@router.get("/users", response_model=list[UserOut])
async def list_users(
    user: User = Depends(require_role(Role.admin)),
    session: AsyncSession = Depends(get_session),
):
    return await UserRepository(session, user.tenant_id).list()


@router.post("/users", response_model=InviteOut, status_code=201)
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
        role=body.role,
        department_id=body.department_id,
    )
    token = issue_invite(user)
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
    return invite_response(user, token)


@router.post("/users/{user_id}/invite", response_model=InviteOut)
async def reissue_invite(
    user_id: int,
    admin: User = Depends(require_role(Role.admin)),
    session: AsyncSession = Depends(get_session),
):
    """Send a new invite when the old one expired or was lost."""
    user = await UserRepository(session, admin.tenant_id).get(user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    # Lock the row, so this cannot overlap with the user accepting the old invite.
    await session.refresh(user, with_for_update=True)
    if user.is_active:
        raise HTTPException(status_code=409, detail="User has already accepted")

    token = issue_invite(user)
    AuditRepository(session, admin.tenant_id).record(
        admin, "user.invite_reissued", "user", user.id
    )
    await session.commit()
    return invite_response(user, token)
