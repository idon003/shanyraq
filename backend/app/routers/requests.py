from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_session
from app.deps import get_current_user
from app.models import Status, User
from app.permissions import can_manage_department
from app.repositories import (
    AuditRepository,
    CommentRepository,
    DepartmentRepository,
    RequestRepository,
    UserRepository,
)
from app.schemas import (
    AssignIn,
    AuditLogOut,
    CommentIn,
    CommentOut,
    RequestIn,
    RequestOut,
    RequestPage,
    StatusIn,
)
from app.workflow import can_change_status, is_valid_transition

router = APIRouter(prefix="/requests", tags=["requests"])


async def get_request_or_404(
    request_id: int, user: User, session: AsyncSession, lock=False
):
    """Load a request, or 404 if it does not exist or the user cannot see it.

    Pass lock=True when the request is about to be changed.
    """
    request = await RequestRepository(session, user.tenant_id).get_visible(
        request_id, user, lock
    )
    if request is None:
        raise HTTPException(status_code=404, detail="Request not found")
    return request


@router.post("", response_model=RequestOut, status_code=201)
async def create_request(
    body: RequestIn,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    department = await DepartmentRepository(session, user.tenant_id).get(
        body.department_id
    )
    if department is None:
        raise HTTPException(status_code=404, detail="Department not found")

    request = RequestRepository(session, user.tenant_id).add(
        title=body.title,
        description=body.description,
        department_id=body.department_id,
        created_by_id=user.id,
    )
    await session.flush()  # gives the new request its id
    AuditRepository(session, user.tenant_id).record(
        user,
        "request.created",
        "request",
        request.id,
        after={"status": request.status.value, "department_id": request.department_id},
    )
    await session.commit()
    return request


@router.get("", response_model=RequestPage)
async def list_requests(
    status: Status | None = None,
    department_id: int | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    items, total = await RequestRepository(session, user.tenant_id).list_visible(
        user, status, department_id, limit, offset
    )
    return RequestPage(items=items, total=total, limit=limit, offset=offset)


@router.get("/{request_id}", response_model=RequestOut)
async def get_request(
    request_id: int,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    return await get_request_or_404(request_id, user, session)


@router.post("/{request_id}/assign", response_model=RequestOut)
async def assign_request(
    request_id: int,
    body: AssignIn,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    request = await get_request_or_404(request_id, user, session, lock=True)

    if not can_manage_department(user, request.department_id):
        raise HTTPException(status_code=403, detail="Not allowed")
    if not is_valid_transition(request.status, Status.assigned):
        raise HTTPException(
            status_code=409, detail=f"Cannot assign a {request.status.value} request"
        )

    assignee = await UserRepository(session, user.tenant_id).get(body.assignee_id)
    if assignee is None:
        raise HTTPException(status_code=404, detail="Assignee not found")
    if assignee.department_id != request.department_id:
        raise HTTPException(
            status_code=400, detail="Assignee must belong to the request's department"
        )

    before = {"status": request.status.value, "assignee_id": request.assignee_id}
    request.assignee_id = assignee.id
    request.status = Status.assigned
    AuditRepository(session, user.tenant_id).record(
        user,
        "request.assigned",
        "request",
        request.id,
        before=before,
        after={"status": request.status.value, "assignee_id": request.assignee_id},
    )
    await session.commit()
    return request


@router.post("/{request_id}/status", response_model=RequestOut)
async def change_status(
    request_id: int,
    body: StatusIn,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    request = await get_request_or_404(request_id, user, session, lock=True)

    if body.status == Status.assigned:
        raise HTTPException(
            status_code=400, detail="Use /assign to assign a request to someone"
        )
    if not can_change_status(user, request, body.status):
        raise HTTPException(status_code=403, detail="Not allowed")
    if not is_valid_transition(request.status, body.status):
        raise HTTPException(
            status_code=409,
            detail=f"Cannot go from {request.status.value} to {body.status.value}",
        )

    before = {"status": request.status.value}
    request.status = body.status
    AuditRepository(session, user.tenant_id).record(
        user,
        "request.status_changed",
        "request",
        request.id,
        before=before,
        after={"status": request.status.value},
    )
    await session.commit()
    return request


@router.get("/{request_id}/history", response_model=list[AuditLogOut])
async def request_history(
    request_id: int,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    await get_request_or_404(request_id, user, session)
    return await AuditRepository(session, user.tenant_id).list_for("request", request_id)


@router.get("/{request_id}/comments", response_model=list[CommentOut])
async def list_comments(
    request_id: int,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    await get_request_or_404(request_id, user, session)
    return await CommentRepository(session, user.tenant_id).list_for_request(request_id)


@router.post("/{request_id}/comments", response_model=CommentOut, status_code=201)
async def add_comment(
    request_id: int,
    body: CommentIn,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    await get_request_or_404(request_id, user, session)
    comment = CommentRepository(session, user.tenant_id).add(
        request_id=request_id, author_id=user.id, body=body.body
    )
    await session.commit()
    return comment
