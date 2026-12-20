from app.models import Request, Status, User
from app.permissions import can_manage_department

# Which status a request can move to from each status.
# done, rejected and cancelled are final.
ALLOWED_TRANSITIONS = {
    Status.submitted: {Status.assigned, Status.rejected, Status.cancelled},
    Status.assigned: {Status.in_progress, Status.rejected, Status.cancelled},
    Status.in_progress: {Status.done, Status.rejected},
}


def is_valid_transition(current: Status, new: Status) -> bool:
    return new in ALLOWED_TRANSITIONS.get(current, set())


def can_change_status(user: User, request: Request, new: Status) -> bool:
    """Who may move a request to the new status."""
    if new == Status.cancelled:
        return request.created_by_id == user.id
    if can_manage_department(user, request.department_id):
        return True
    # The person doing the work can start it and finish it.
    return new in (Status.in_progress, Status.done) and request.assignee_id == user.id
