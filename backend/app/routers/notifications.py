from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_session
from app.deps import require_role
from app.models import Role, User
from app.repositories import NotificationRepository
from app.schemas import FailedNotificationOut

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("/failed", response_model=list[FailedNotificationOut])
async def list_failed(
    user: User = Depends(require_role(Role.admin)),
    session: AsyncSession = Depends(get_session),
):
    return await NotificationRepository(session, user.tenant_id).list_failed()
