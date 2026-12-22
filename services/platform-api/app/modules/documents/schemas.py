from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

ItemKind = Literal[
    "business_rule",
    "user_story",
    "acceptance_criterion",
    "nfr",
    "constraint",
    "assumption",
    "functional_requirement",
]


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    requirement_id: UUID | None
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    status: str
    page_count: int | None
    error: str | None
    created_at: datetime
    created_by: UUID
    pending: int = 0
    accepted: int = 0
    rejected: int = 0


class StatementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    seq: int
    text: str
    page: int | None
    section: str | None
    suggested_type: str
    confidence: float
    status: str
    item_id: UUID | None


class AcceptIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    statement_ids: list[UUID] = Field(min_length=1, max_length=400)
    type_overrides: dict[UUID, ItemKind] = Field(default_factory=dict)


class RejectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    statement_ids: list[UUID] = Field(min_length=1, max_length=400)
    reason: Annotated[str, StringConstraints(max_length=1000)] | None = None
