from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import hash_password, new_invite_token, verify_password
from app.db.session import get_session
from app.deps import get_current_user, require_role
from app.models import Role, Tenant, User
from app.notifications import cancel_pending, notify
from app.repositories import AuditRepository, DepartmentRepository, UserRepository
from app.routers.auth import make_tokens
from app.schemas import ChangePasswordIn, TokenOut, UserIn, UserOut, UserUpdate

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


def send_invite(session: AsyncSession, user: User):
    """Give the user a new invite token and email it. Earlier tokens stop working.

    The token is only ever sent to the user's email, so the admin never sees it.
    """
    token, user.invite_token_hash = new_invite_token()
    user.invite_expires_at = datetime.now(timezone.utc) + timedelta(
        days=settings.invite_expire_days
    )
    notify(
        session,
        user,
        "invite",
        "You are invited to Shanyraq",
        f"Hello {user.full_name},\n\n"
        "Set your password with POST /auth/accept-invite. "
        f"The invite works once and expires in {settings.invite_expire_days} days.\n\n"
        f"Invite token: {token}",
    )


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
    send_invite(session, user)  # after the flush: it needs the user's id
    await session.commit()
    return user


@router.post("/users/{user_id}/invite", response_model=UserOut)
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
    if user.is_disabled:
        raise HTTPException(status_code=409, detail="User is disabled")
    if user.password_hash is not None:
        raise HTTPException(status_code=409, detail="User has already accepted")

    await cancel_pending(session, user, kind="invite")
    send_invite(session, user)
    AuditRepository(session, admin.tenant_id).record(
        admin, "user.invite_reissued", "user", user.id
    )
    await session.commit()
    return user


@router.patch("/users/{user_id}", response_model=UserOut)
async def update_user(
    user_id: int,
    body: UserUpdate,
    admin: User = Depends(require_role(Role.admin)),
    session: AsyncSession = Depends(get_session),
):
    """Change a user's role or department, or disable and re-enable them."""
    # One user change at a time per company. Without this, two admins could
    # disable each other at the same moment and leave the company with none.
    await session.execute(
        select(Tenant.id)
        .where(Tenant.id == admin.tenant_id)
        .with_for_update(key_share=True)
    )
    await session.refresh(admin)
    if admin.role != Role.admin or admin.is_disabled:
        raise HTTPException(status_code=403, detail="Not allowed")

    user = await UserRepository(session, admin.tenant_id).get(user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    await session.refresh(user, with_for_update=True)

    changes = body.model_dump(exclude_unset=True)
    # null only means something for department_id
    changes = {
        field: value
        for field, value in changes.items()
        if value is not None or field == "department_id"
    }
    if user.id == admin.id and (
        changes.get("is_disabled") or changes.get("role", Role.admin) != Role.admin
    ):
        raise HTTPException(
            status_code=409, detail="You cannot disable or demote yourself"
        )
    if changes.get("department_id") is not None:
        department = await DepartmentRepository(session, admin.tenant_id).get(
            changes["department_id"]
        )
        if department is None:
            raise HTTPException(status_code=404, detail="Department not found")

    before = {field: getattr(user, field) for field in changes}
    for field, value in changes.items():
        setattr(user, field, value)

    if changes.get("is_disabled"):
        user.token_version += 1  # logs them out everywhere
        user.invite_token_hash = None
        await cancel_pending(session, user)

    AuditRepository(session, admin.tenant_id).record(
        admin, "user.updated", "user", user.id, before=before, after=changes
    )
    await session.commit()
    return user
