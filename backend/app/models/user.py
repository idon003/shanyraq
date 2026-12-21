import enum
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Role(str, enum.Enum):
    employee = "employee"
    manager = "manager"
    admin = "admin"


class User(Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("tenant_id", "email"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"))
    email: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(200))
    # Empty until an invited user accepts the invite and chooses a password.
    password_hash: Mapped[str | None] = mapped_column(String(255))
    # Only the hash of the invite token is stored, like a password.
    invite_token_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    invite_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Written into every token. Raising it logs the user out everywhere.
    token_version: Mapped[int] = mapped_column(default=0, server_default="0")
    role: Mapped[Role] = mapped_column(
        Enum(Role, native_enum=False), default=Role.employee
    )

    @property
    def is_active(self) -> bool:
        return self.password_hash is not None
