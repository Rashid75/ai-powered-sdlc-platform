from datetime import date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]
Option = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AssignmentIn(_In):
    user_id: UUID
    role: Annotated[str, StringConstraints(max_length=40)]
    reason: Annotated[str, StringConstraints(max_length=1000)] | None = None
    is_mandatory: bool = False


class AssignmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    requirement_id: UUID
    user_id: UUID
    user_name: str | None = None
    role: str
    reason: str | None
    origin: str
    status: str
    is_mandatory: bool
    created_at: datetime
    # Filled for the stakeholder screen: what this person does in the phase, how many questions
    # are (or will be) theirs, and the earliest date they are asked to respond by.
    responsibility: str | None = None
    question_count: int = 0
    respond_by: date | None = None


class SendPlanIn(_In):
    """Optional stakeholders to keep; mandatory ones are always kept."""

    include_ids: list[UUID] = Field(default_factory=list, max_length=50)


class RemindIn(_In):
    """Questions to remind about; empty means every open question."""

    question_ids: list[UUID] = Field(default_factory=list, max_length=100)
    escalate: bool = False


class SendPlanOut(BaseModel):
    sent: int
    recipients: int
    unassigned: list[str]


class SuggestionOut(BaseModel):
    user_id: UUID
    user_name: str
    role: str
    reason: str
    is_mandatory: bool
    already_assigned: bool


class QuestionCreate(_In):
    text: Text
    rationale: Annotated[str, StringConstraints(max_length=2000)] | None = None
    section: Annotated[str, StringConstraints(max_length=50)] | None = None
    options: list[Option] = Field(default_factory=list, max_length=10)
    affected_item_ids: list[UUID] = Field(default_factory=list, max_length=50)
    owner_id: UUID | None = None
    due_date: date | None = None
    is_mandatory: bool = False


class QuestionUpdate(_In):
    text: Text | None = None
    rationale: Annotated[str, StringConstraints(max_length=2000)] | None = None
    options: list[Option] | None = None
    owner_id: UUID | None = None
    due_date: date | None = None
    is_mandatory: bool | None = None


class SendIn(_In):
    question_ids: list[UUID] = Field(min_length=1, max_length=100)


class AnswerIn(_In):
    body: Text
    selected_option: Option | None = None


class AnswerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    author_id: UUID
    author_name: str | None = None
    body: str
    selected_option: str | None
    is_accepted: bool
    created_at: datetime


class QuestionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    requirement_id: UUID
    key: str
    text: str
    rationale: str | None
    section: str | None
    options: list[str]
    affected_item_ids: list[UUID]
    owner_id: UUID | None
    owner_name: str | None = None
    suggested_role: str | None
    due_date: date | None
    is_mandatory: bool
    status: str
    origin: str
    agent_run_id: UUID | None
    sent_at: datetime | None
    reminder_count: int
    escalated_at: datetime | None
    close_reason: str | None
    created_at: datetime
    is_overdue: bool = False
    answers: list[AnswerOut] = Field(default_factory=list)


class ConfirmAnswerIn(_In):
    answer_id: UUID


class CloseIn(_In):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=2000)]


class Position(_In):
    user_id: UUID
    position: Text


class ConflictIn(_In):
    title: Title
    description: Text
    positions: list[Position] = Field(min_length=2, max_length=10)
    question_ids: list[UUID] = Field(default_factory=list)


class ConflictOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    description: str
    positions: list[dict[str, Any]]
    question_ids: list[UUID]
    status: str
    origin: str
    decision_id: UUID | None
    created_at: datetime


class DecisionIn(_In):
    title: Title
    decision: Text
    rationale: Annotated[str, StringConstraints(max_length=5000)] | None = None
    conflict_id: UUID | None = None
    question_ids: list[UUID] = Field(default_factory=list)
    affected_item_ids: list[UUID] = Field(default_factory=list)


class DecisionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    key: str
    title: str
    decision: str
    rationale: str | None
    decided_by: UUID
    decided_by_name: str | None = None
    conflict_id: UUID | None
    question_ids: list[UUID]
    affected_item_ids: list[UUID]
    created_at: datetime


class CommentIn(_In):
    entity_type: Literal["requirement", "item", "question", "conflict"] = "requirement"
    entity_id: UUID | None = None
    parent_id: UUID | None = None
    body: Text
    mentions: list[UUID] = Field(default_factory=list, max_length=20)


class CommentEdit(_In):
    body: Text


class CommentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    entity_type: str
    entity_id: UUID
    parent_id: UUID | None
    author_id: UUID
    author_name: str | None = None
    body: str
    mentions: list[UUID]
    edited_at: datetime | None
    deleted_at: datetime | None
    created_at: datetime


class StakeholderOverview(BaseModel):
    assignments: list[AssignmentOut]
    template_name: str | None = None
    mandatory_roles: list[str] = []
    approval_roles: list[str] = []
    phase_roles: list[str] = []
    draft_questions: int = 0
    open_questions: int
    mandatory_open: int
    overdue: int
    open_conflicts: int
