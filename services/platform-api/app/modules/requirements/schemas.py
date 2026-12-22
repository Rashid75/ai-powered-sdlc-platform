from datetime import date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.modules.requirements.domain import (
    ConfirmationState,
    FindingKind,
    FindingStatus,
    IntakeChannel,
    ItemType,
    LinkType,
    NFRCategory,
    Priority,
    Severity,
    SourceType,
    Stage,
    Status,
    TraceTarget,
)

Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]
Long = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20000)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)]


# ---------------------------------------------------------------- item bodies (per type)


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StoryBody(_Body):
    as_a: Short
    i_want: Long
    so_that: Long


class CriterionBody(_Body):
    given: Long
    when: Long
    then: Long


class NFRBody(_Body):
    category: NFRCategory
    target: Short = Field(description="Measurable target, e.g. 'p95 < 2 s at 200 rps'")
    owner_role: str | None = None


class ConstraintBody(_Body):
    category: Literal["regulatory", "technical", "data", "business"]
    detail: Long | None = None


class EdgeCaseBody(_Body):
    scenario: Long
    expected_behaviour: Long | None = None
    applies: bool | None = None


class DetailBody(_Body):
    detail: Long | None = None


BODY_MODELS: dict[str, type[_Body]] = {
    "user_story": StoryBody,
    "acceptance_criterion": CriterionBody,
    "nfr": NFRBody,
    "constraint": ConstraintBody,
    "edge_case": EdgeCaseBody,
    "business_rule": DetailBody,
    "assumption": DetailBody,
    "functional_requirement": DetailBody,
}


def validate_body(item_type: str, body: dict[str, Any]) -> dict[str, Any]:
    return BODY_MODELS[item_type].model_validate(body).model_dump(exclude_none=True)


# ---------------------------------------------------------------- requirements


class RequirementCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Title
    description: Long
    requirement_type: Literal[
        "payment_workflow",
        "new_feature",
        "api_integration",
        "regulatory_change",
        "ui_enhancement",
        "bug_fix",
    ]
    template_id: UUID | None = None
    intake_channel: IntakeChannel = "form"
    priority: Priority = "medium"
    business_objective: Note | None = None
    target_release: Annotated[str, StringConstraints(max_length=60)] | None = None
    due_date: date | None = None
    owner_id: UUID | None = None


class RequirementUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Title | None = None
    description: Long | None = None
    priority: Priority | None = None
    business_objective: Note | None = None
    target_release: Annotated[str, StringConstraints(max_length=60)] | None = None
    due_date: date | None = None
    owner_id: UUID | None = None


class RequirementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    key: str
    title: str
    description: str
    business_objective: str | None
    requirement_type: str
    template_id: UUID
    intake_channel: str
    stage: Stage
    status: Status
    priority: Priority
    owner_id: UUID
    owner_name: str | None = None
    target_release: str | None
    due_date: date | None
    current_version_label: str
    baseline_version_id: UUID | None
    is_locked: bool
    completeness: int
    created_at: datetime
    updated_at: datetime
    open_questions: int = 0
    item_counts: dict[str, int] = Field(default_factory=dict)


class RequirementDelete(BaseModel):
    """The key is typed to confirm; the reason is kept on the requirement and in the audit trail."""

    model_config = ConfigDict(extra="forbid")

    confirm_key: str = Field(max_length=20)
    reason: str = Field(min_length=10, max_length=500)


class DeletedRequirementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    key: str
    title: str
    status: Status
    deleted_at: datetime
    deleted_by_name: str | None = None
    delete_reason: str | None


class RequirementListOut(BaseModel):
    items: list[RequirementOut]
    total: int
    limit: int
    offset: int
    status_counts: dict[str, int]


# ---------------------------------------------------------------- items


class SourceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_type: SourceType
    source_id: UUID | None = None
    reference: Short
    excerpt: Annotated[str, StringConstraints(max_length=4000)] | None = None


class SourceOut(SourceIn):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    created_at: datetime


class ItemCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_type: ItemType
    title: Short
    body: dict[str, Any] = Field(default_factory=dict)
    section: Annotated[str, StringConstraints(max_length=50)] | None = None
    priority: Priority | None = None
    parent_id: UUID | None = None
    sources: list[SourceIn] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def _body(self) -> "ItemCreate":
        self.body = validate_body(self.item_type, self.body)
        return self


class ItemUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Short | None = None
    body: dict[str, Any] | None = None
    section: Annotated[str, StringConstraints(max_length=50)] | None = None
    priority: Priority | None = None


class ItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    requirement_id: UUID
    item_type: ItemType
    key: str
    title: str
    body: dict[str, Any]
    section: str | None
    priority: str | None
    confirmation_state: ConfirmationState
    origin: str
    parent_id: UUID | None
    agent_run_id: UUID | None
    confidence: float | None
    confirmed_by: UUID | None
    confirmed_by_name: str | None = None
    confirmed_at: datetime | None
    confirmation_note: str | None
    rejected_reason: str | None
    created_by: UUID
    created_at: datetime
    updated_at: datetime
    sources: list[SourceOut] = Field(default_factory=list)


class ConfirmIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_ids: list[UUID] = Field(min_length=1, max_length=200)
    note: Note | None = None


class RejectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_ids: list[UUID] = Field(min_length=1, max_length=200)
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=2000)]


# ---------------------------------------------------------------- findings


class FindingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    kind: FindingKind
    title: str | None
    text: str
    severity: Severity
    section: str | None
    status: FindingStatus
    origin: str
    agent_run_id: UUID | None
    question_id: UUID | None
    resolution_note: str | None
    created_at: datetime
    citations: list[dict[str, Any]] = []


class FindingUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: FindingStatus
    resolution_note: Note | None = None


class FindingCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: FindingKind
    text: Long
    severity: Severity = "medium"
    section: str | None = None


# ---------------------------------------------------------------- versions, links, quality


class VersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    requirement_id: UUID
    label: str
    status: str
    content_hash: str
    change_reason: str | None
    approved_at: datetime | None
    created_at: datetime
    created_by: UUID


class VersionDetailOut(VersionOut):
    snapshot: dict[str, Any]


class StartChangeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=2000)]


class VersionDiff(BaseModel):
    from_label: str
    to_label: str
    added: list[dict[str, Any]]
    removed: list[dict[str, Any]]
    changed: list[dict[str, Any]]


class TraceLinkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    from_item_id: UUID
    target_kind: TraceTarget
    target_item_id: UUID | None = None
    target_ref: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = (
        None
    )
    link_type: LinkType = "verifies"

    @model_validator(mode="after")
    def _target(self) -> "TraceLinkIn":
        if self.target_kind == "item" and self.target_item_id is None:
            raise ValueError("target_item_id is required for item links")
        if self.target_kind != "item" and not self.target_ref:
            raise ValueError("target_ref is required for external links")
        return self


class TraceLinkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    from_item_id: UUID
    target_kind: str
    target_item_id: UUID | None
    target_ref: str | None
    link_type: str
    created_at: datetime


class QualityReportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    version_label: str
    overall_score: int
    dimensions: list[dict[str, Any]]
    issues: list[dict[str, Any]]
    agent_run_id: UUID | None
    created_at: datetime


class TraceRow(BaseModel):
    requirement_key: str
    story_key: str | None
    story_title: str | None
    criterion_key: str | None
    criterion_title: str | None
    tests: list[str]
    external_issues: list[str]
    gap: str | None
