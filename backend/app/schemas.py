from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field

from app.models import Priority, Role, Status

Email = Annotated[EmailStr, AfterValidator(str.lower)]
Slug = Annotated[str, Field(pattern=r"^[a-z0-9-]{3,50}$")]
Password = Annotated[str, Field(min_length=8, max_length=100)]


class RegisterIn(BaseModel):
    company_name: str = Field(min_length=1, max_length=200)
    company_slug: Slug
    email: Email
    full_name: str = Field(min_length=1, max_length=200)
    password: Password


class LoginIn(BaseModel):
    company_slug: Slug
    email: Email
    password: str


class RefreshIn(BaseModel):
    refresh_token: str


class TokenOut(BaseModel):
    access_token: str
    refresh_token: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    role: Role
    department_id: int | None
    is_active: bool
    is_disabled: bool


class UserIn(BaseModel):
    email: Email
    full_name: str = Field(min_length=1, max_length=200)
    role: Role = Role.employee
    department_id: int | None = None


class UserUpdate(BaseModel):
    """Send only the fields you want to change. department_id: null removes it."""

    role: Role | None = None
    department_id: int | None = None
    is_disabled: bool | None = None


class AcceptInviteIn(BaseModel):
    invite_token: str
    password: Password


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: Password


class DepartmentIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    sla_hours: int = Field(default=72, ge=1, le=720)


class DepartmentUpdate(BaseModel):
    sla_hours: int = Field(ge=1, le=720)


class DepartmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    sla_hours: int


class RequestIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=5000)
    department_id: int
    priority: Priority = Priority.normal


class RequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    description: str
    status: Status
    priority: Priority
    sla_due_at: datetime | None
    escalated_at: datetime | None
    completed_at: datetime | None
    created_by_id: int
    department_id: int
    assignee_id: int | None
    created_at: datetime
    updated_at: datetime


class RequestPage(BaseModel):
    items: list[RequestOut]
    total: int
    limit: int
    offset: int


class AssignIn(BaseModel):
    assignee_id: int


class ReassignIn(BaseModel):
    assignee_id: int
    # Who you believe has it now. If that changed meanwhile, you get a 409.
    current_assignee_id: int


class StatusIn(BaseModel):
    status: Status


class CommentIn(BaseModel):
    body: str = Field(min_length=1, max_length=5000)


class CommentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    request_id: int
    author_id: int
    body: str
    created_at: datetime


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    actor_id: int | None  # None for actions done by the system
    action: str
    before: dict | None
    after: dict | None
    created_at: datetime


class FailedNotificationOut(BaseModel):
    """The email text is left out on purpose."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    kind: str
    subject: str
    attempts: int
    last_error: str | None
    created_at: datetime


class WorkloadOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    department_id: int
    name: str
    open: int
    overdue: int
    done: int
    avg_resolution_hours: float | None  # None until something is done
