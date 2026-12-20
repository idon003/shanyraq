import pytest

from app.models import Request, Role, Status, User
from app.workflow import can_change_status, is_valid_transition


@pytest.mark.parametrize(
    "current, new, valid",
    [
        (Status.submitted, Status.assigned, True),
        (Status.submitted, Status.cancelled, True),
        (Status.submitted, Status.done, False),
        (Status.assigned, Status.in_progress, True),
        (Status.assigned, Status.submitted, False),
        (Status.in_progress, Status.done, True),
        (Status.in_progress, Status.cancelled, False),
        (Status.done, Status.in_progress, False),
        (Status.rejected, Status.assigned, False),
        (Status.cancelled, Status.submitted, False),
    ],
)
def test_transitions(current, new, valid):
    assert is_valid_transition(current, new) is valid


def make_request():
    return Request(created_by_id=1, department_id=10, assignee_id=2)


@pytest.mark.parametrize(
    "user, new, allowed",
    [
        # the creator can cancel, nobody else can
        (User(id=1, role=Role.employee), Status.cancelled, True),
        (User(id=9, role=Role.admin), Status.cancelled, False),
        # the manager of the department and admins can reject
        (User(id=3, role=Role.manager, department_id=10), Status.rejected, True),
        (User(id=3, role=Role.manager, department_id=11), Status.rejected, False),
        (User(id=9, role=Role.admin), Status.rejected, True),
        # the assignee can start and finish, but not reject
        (User(id=2, role=Role.employee, department_id=10), Status.in_progress, True),
        (User(id=2, role=Role.employee, department_id=10), Status.done, True),
        (User(id=2, role=Role.employee, department_id=10), Status.rejected, False),
        # the creator cannot move their own request forward
        (User(id=1, role=Role.employee), Status.in_progress, False),
    ],
)
def test_who_can_change_status(user, new, allowed):
    assert can_change_status(user, make_request(), new) is allowed
