from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

DataClassification = Literal["internal", "confidential", "restricted"]
ProjectKey = Annotated[
    str,
    BeforeValidator(lambda v: v.strip().upper() if isinstance(v, str) else v),
    StringConstraints(pattern=r"^[A-Z][A-Z0-9]{1,9}$"),
]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
Text_ = Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)]


class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: ProjectKey
    name: Name
    description: Text_ | None = None
    data_classification: DataClassification = "confidential"


class ProjectUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name | None = None
    description: Text_ | None = None
    data_classification: DataClassification | None = None
    owner_id: UUID | None = None


class ProjectDelete(BaseModel):
    """The key is typed to confirm; the reason is kept with the project and in the audit trail."""

    confirm_key: str = Field(max_length=10)
    reason: str = Field(min_length=10, max_length=500)


class DeletedProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    key: str
    name: str
    data_classification: str
    deleted_at: datetime | None
    deleted_by_name: str | None = None
    delete_reason: str | None


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    key: str
    name: str
    description: str | None
    status: str
    data_classification: str
    owner_id: UUID
    owner_name: str | None = None
    created_at: datetime
    updated_at: datetime
    my_roles: list[str] = []
