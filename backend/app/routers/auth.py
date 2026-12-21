from datetime import datetime, timezone

import jwt
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import (
    create_token,
    decode_token,
    hash_invite_token,
    hash_password,
    verify_password,
)
from app.db.session import get_session
from app.models import Role, Tenant, User
from app.repositories import AuditRepository, UserRepository
from app.schemas import AcceptInviteIn, LoginIn, RefreshIn, RegisterIn, TokenOut

router = APIRouter(prefix="/auth", tags=["auth"])


def make_tokens(user: User) -> TokenOut:
    return TokenOut(
        access_token=create_token(user, "access"),
        refresh_token=create_token(user, "refresh"),
    )


@router.post("/register", response_model=TokenOut, status_code=201)
async def register(body: RegisterIn, session: AsyncSession = Depends(get_session)):
    """Create a company together with its first admin."""
    tenant = Tenant(name=body.company_name, slug=body.company_slug)
    session.add(tenant)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Company slug is already taken")

    admin = UserRepository(session, tenant.id).add(
        email=body.email,
        full_name=body.full_name,
        password_hash=hash_password(body.password),
        role=Role.admin,
    )
    await session.commit()
    return make_tokens(admin)


@router.post("/login", response_model=TokenOut)
async def login(body: LoginIn, session: AsyncSession = Depends(get_session)):
    tenant = await session.scalar(select(Tenant).where(Tenant.slug == body.company_slug))

    user = None
    if tenant is not None:
        user = await UserRepository(session, tenant.id).get_by_email(body.email)

    if (
        user is None
        or not user.is_active
        or not verify_password(body.password, user.password_hash)
    ):
        raise HTTPException(status_code=401, detail="Wrong company, email or password")
    return make_tokens(user)


@router.post("/refresh", response_model=TokenOut)
async def refresh(body: RefreshIn, session: AsyncSession = Depends(get_session)):
    try:
        payload = decode_token(body.refresh_token, "refresh")
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Invalid refresh token")

    user = await UserRepository(session, payload["tid"]).get(int(payload["sub"]))
    if user is None or payload.get("ver") != user.token_version:
        raise HTTPException(status_code=401, detail="Invalid refresh token")
    return make_tokens(user)


@router.post("/accept-invite", response_model=TokenOut)
async def accept_invite(
    body: AcceptInviteIn, session: AsyncSession = Depends(get_session)
):
    """An invited user chooses their password and is logged in."""
    # Not filtered by tenant: the caller is not logged in yet, and the random
    # token is what identifies the user. The row is locked so it works only once.
    user = await session.scalar(
        select(User)
        .where(User.invite_token_hash == hash_invite_token(body.invite_token))
        .with_for_update()
    )
    if user is None or user.invite_expires_at < datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="Invalid or expired invite")

    user.password_hash = hash_password(body.password)
    user.invite_token_hash = None
    user.invite_expires_at = None
    AuditRepository(session, user.tenant_id).record(
        user, "user.invite_accepted", "user", user.id
    )
    await session.commit()
    return make_tokens(user)
