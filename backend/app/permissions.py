from app.models import Role, User


def can_manage_department(user: User, department_id: int) -> bool:
    """Admins manage every department, managers only their own."""
    if user.role == Role.admin:
        return True
    if user.role == Role.manager:
        return user.department_id == department_id
    return False
