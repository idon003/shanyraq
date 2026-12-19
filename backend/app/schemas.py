from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field

from app.models import Role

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


class UserIn(BaseModel):
    email: Email
    full_name: str = Field(min_length=1, max_length=200)
    password: Password
    role: Role = Role.employee
    department_id: int | None = None


class DepartmentIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class DepartmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
