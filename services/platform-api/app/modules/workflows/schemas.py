from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=2000)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


class CheckOut(BaseModel):
    key: str
    label: str
    passed: bool
    detail: str


class GateOut(BaseModel):
    ready: bool
    checks: list[CheckOut]
    approval_roles: list[str]
    signed_roles: list[str]


class MoveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    to_stage: Literal[
        "intake",
        "ai_analysis",
        "stakeholders",
        "discovery",
        "consolidation",
        "generation",
        "validation",
    ]
    reason: Reason


class SubmitIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: Note | None = None


class DecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approved", "changes_requested", "rejected"]
    comment: Note | None = None
    # Role checklist items the reviewer ticked (kept with the decision for audit).
    checklist: list[Annotated[str, StringConstraints(max_length=200)]] = Field(
        default_factory=list, max_length=20
    )


class MissingIn(BaseModel):
    """A reviewer reports a missing requirement (mock 19)."""

    model_config = ConfigDict(extra="forbid")

    issue_type: Literal["missing_requirement", "unclear_rule", "conflict", "other"]
    what: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=2000)]
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=5, max_length=2000)
    ]
    owner_id: UUID
    due_date: date | None = None


class ReviewOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    requirement_id: UUID
    version_label: str
    content_hash: str
    kind: str = "signoff"
    checklist: list[str] = []
    role: str
    reviewer_id: UUID
    reviewer_name: str | None = None
    decision: str
    comment: str | None
    mfa_verified: bool
    auth_method: str | None
    decided_at: datetime | None
    created_at: datetime


class TransitionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    from_stage: str
    to_stage: str
    from_status: str
    to_status: str
    reason: str | None
    created_by: UUID
    created_at: datetime


class HandoffIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    notes: Note | None = None


class HandoffOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    version_label: str
    content_hash: str
    notes: str | None
    created_at: datetime
    created_by: UUID


class ChangeResolveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    done: bool = True
    resolution: Note | None = None


class ChangeRequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    review_id: UUID
    version_label: str
    stage: str
    text: str
    status: str
    resolution: str | None
    resolved_by: UUID | None
    resolved_by_name: str | None = None
    resolved_at: datetime | None
    created_by: UUID
    requested_by_name: str | None = None
    created_at: datetime
