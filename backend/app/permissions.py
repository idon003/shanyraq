from sqlalchemy import or_, true

from app.models import Request, Role, User


def can_manage_department(user: User, department_id: int) -> bool:
    if user.role == Role.admin:
        return True
    if user.role == Role.manager:
        return user.department_id == department_id
    return False


def visible_requests(user: User):
    if user.role == Role.admin:
        return true()

    conditions = [Request.created_by_id == user.id, Request.assignee_id == user.id]
    if user.role == Role.manager and user.department_id is not None:
        conditions.append(Request.department_id == user.department_id)
    return or_(*conditions)
