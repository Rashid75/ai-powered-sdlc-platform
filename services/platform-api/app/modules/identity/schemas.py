from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.modules.identity.permissions import validate_roles

EmailStr = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, to_lower=True, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
    ),
]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    display_name: str
    job_title: str | None
    global_roles: list[str]
    is_active: bool
    created_at: datetime


class UserDirectoryEntry(BaseModel):
    """Minimal profile visible to every signed-in user (for picking stakeholders)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    display_name: str
    email: str
    job_title: str | None


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    display_name: Name
    job_title: Name | None = None
    global_roles: list[str] = Field(default_factory=list)

    @field_validator("global_roles")
    @classmethod
    def _roles(cls, value: list[str]) -> list[str]:
        return validate_roles(value)


class UserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: Name | None = None
    job_title: Name | None = None
    global_roles: list[str] | None = None
    is_active: bool | None = None

    @field_validator("global_roles")
    @classmethod
    def _roles(cls, value: list[str] | None) -> list[str] | None:
        return None if value is None else validate_roles(value)


class MembershipOut(BaseModel):
    project_id: UUID
    project_roles: list[str]


class MemberOut(BaseModel):
    user: UserDirectoryEntry
    project_roles: list[str]
    added_at: datetime


class MemberUpsert(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    project_roles: list[str] = Field(min_length=1)

    @field_validator("project_roles")
    @classmethod
    def _roles(cls, value: list[str]) -> list[str]:
        roles = validate_roles(value)
        if "administrator" in roles:
            raise ValueError("administrator is a global role, not a project role")
        return roles


class MeOut(BaseModel):
    user: UserOut
    permissions: list[str]
    memberships: list[MembershipOut]
    mfa_verified: bool
    auth_method: str


class DevUser(BaseModel):
    email: str
    display_name: str
    job_title: str | None
    global_roles: list[str]


class AuthConfigOut(BaseModel):
    mode: str
    dev_users: list[DevUser] = []
    oidc_issuer: str | None = None
    oidc_audience: str | None = None
