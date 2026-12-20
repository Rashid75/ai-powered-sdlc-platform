from datetime import date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]
Option = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Point = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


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
    ai_assisted: bool = False


class AnswerAssistIn(_In):
    """The assignee's rough notes, if any; the AI may also draft from the requirement alone."""

    notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)] = ""


class AnswerAssistAI(BaseModel):
    """What the AI must return when helping an assignee write their answer."""

    model_config = ConfigDict(extra="forbid")

    answer: str = Field(
        max_length=5000,
        description="The draft answer; [confirm: ...] where a fact must come from the person",
    )
    needs_your_input: list[Point] = Field(
        max_length=10, description="Each fact the person must supply or check before submitting"
    )


class AnswerAssistOut(BaseModel):
    answer: str
    needs_your_input: list[str]
    provider_kind: str
    model_id: str


class AnswerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    author_id: UUID
    author_name: str | None = None
    body: str
    selected_option: str | None
    is_accepted: bool
    ai_assisted: bool = False
    created_at: datetime


class ReopenOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    reason: str
    from_status: str | None
    created_by: UUID
    by_name: str | None = None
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
    final_draft: str | None = None
    final_draft_open_points: list[str] = Field(default_factory=list)
    final_draft_contradictions: list[str] = Field(default_factory=list)
    final_draft_model: str | None = None
    final_draft_at: datetime | None = None
    final_answer: str | None = None
    final_answer_ai_drafted: bool | None = None
    final_confirmed_at: datetime | None = None
    created_at: datetime
    is_overdue: bool = False
    answers: list[AnswerOut] = Field(default_factory=list)
    # Who reviews and confirms the final answer (the requirement owner, or the reviewer who
    # raised the question; never the person who answered it).
    confirmer_id: UUID | None = None
    confirmer_name: str | None = None
    raised_in_review: bool = False
    # Newest first: each time the owner sent it back to the assignee, and why.
    reopens: list[ReopenOut] = Field(default_factory=list)


class FinalAnswerAI(BaseModel):
    """What the AI must return when drafting a final answer (validated before use)."""

    model_config = ConfigDict(extra="forbid")

    final_answer: str = Field(
        max_length=5000,
        description="One combined answer; empty when the inputs contradict each other",
    )
    open_points: list[Point] = Field(
        max_length=10, description="What is still unclear or needs a follow-up before confirming"
    )
    contradictions: list[Point] = Field(
        max_length=10, description="Where the inputs disagree; never resolved by the AI"
    )


class FinalDraftEdit(_In):
    """A reviewer's edit of the AI draft (their input added to it)."""

    final_answer: Text


class ConfirmQuestionIn(_In):
    """The requirement owner confirms the draft, optionally with a last edit."""

    final_answer: Text | None = None


class CloseIn(_In):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=2000)]


class ReopenIn(_In):
    """Why the question goes back to its assignee: shown to them and kept in the discussion."""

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
    kind: str
    title: str
    description: str
    positions: list[dict[str, Any]]
    question_ids: list[UUID]
    status: str
    origin: str
    decision_id: UUID | None
    suggested_question: str | None = None
    follow_up_question_id: UUID | None = None
    resolution_note: str | None = None
    created_at: datetime


class DismissIn(_In):
    """Why a warning does not matter (a false alarm, or agreed elsewhere). Kept and audited."""

    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=2000)]


class FollowUpIn(_In):
    """The question that settles an undecided point, and who answers it. Sent straight away."""

    text: Text
    owner_id: UUID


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
    entity_type: Literal["requirement", "item", "question", "answer", "conflict"] = "requirement"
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
