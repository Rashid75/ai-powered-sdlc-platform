from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.db.base import AuditedEntity, Base

SCHEMA = "stakeholders"


def _uuid(nullable: bool = False, index: bool = False) -> Mapped[Any]:
    return mapped_column(PG_UUID(as_uuid=True), nullable=nullable, index=index)


class Assignment(AuditedEntity, Base):
    """A person taking part in a requirement in a given role."""

    __tablename__ = "assignments"
    __table_args__ = (
        UniqueConstraint("requirement_id", "user_id", "role"),
        CheckConstraint("status IN ('suggested', 'assigned', 'removed')", name="status"),
        CheckConstraint("origin IN ('manual', 'template', 'ai')", name="origin"),
        {"schema": SCHEMA},
    )

    requirement_id: Mapped[UUID] = _uuid(index=True)
    project_id: Mapped[UUID] = _uuid(index=True)
    user_id: Mapped[UUID] = _uuid(index=True)
    role: Mapped[str] = mapped_column(String(40), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    origin: Mapped[str] = mapped_column(String(10), nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False)
    is_mandatory: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    agent_run_id: Mapped[UUID | None] = _uuid(nullable=True)


class Question(AuditedEntity, Base):
    __tablename__ = "questions"
    __table_args__ = (
        UniqueConstraint("requirement_id", "number"),
        CheckConstraint(
            "status IN ('draft', 'open', 'answered', 'confirmed', 'closed')", name="status"
        ),
        {"schema": SCHEMA},
    )

    requirement_id: Mapped[UUID] = _uuid(index=True)
    project_id: Mapped[UUID] = _uuid(index=True)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    key: Mapped[str] = mapped_column(String(20), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    rationale: Mapped[str | None] = mapped_column(Text)
    section: Mapped[str | None] = mapped_column(String(50))
    options: Mapped[list[str]] = mapped_column(JSONB, nullable=False, server_default="[]")
    affected_item_ids: Mapped[list[UUID]] = mapped_column(
        ARRAY(PG_UUID(as_uuid=True)), nullable=False, server_default="{}"
    )
    owner_id: Mapped[UUID | None] = _uuid(nullable=True, index=True)
    suggested_role: Mapped[str | None] = mapped_column(String(40))
    due_date: Mapped[date | None] = mapped_column(Date)
    is_mandatory: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="draft")
    origin: Mapped[str] = mapped_column(String(10), nullable=False)
    agent_run_id: Mapped[UUID | None] = _uuid(nullable=True)
    finding_id: Mapped[UUID | None] = _uuid(nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sent_by: Mapped[UUID | None] = _uuid(nullable=True)
    reminder_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    last_reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    escalated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    close_reason: Mapped[str | None] = mapped_column(Text)
    # The AI draft of the final answer, built from the answers, their replies and the
    # discussion; reviewers edit it, the requirement owner confirms it.
    final_draft: Mapped[str | None] = mapped_column(Text)
    final_draft_open_points: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default="[]"
    )
    final_draft_contradictions: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default="[]"
    )
    final_draft_model: Mapped[str | None] = mapped_column(String(100))
    final_draft_by: Mapped[UUID | None] = _uuid(nullable=True)
    final_draft_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    final_draft_edited_by: Mapped[UUID | None] = _uuid(nullable=True)
    # The one confirmed answer later stages use.
    final_answer: Mapped[str | None] = mapped_column(Text)
    final_answer_ai_drafted: Mapped[bool | None] = mapped_column(Boolean)
    final_confirmed_by: Mapped[UUID | None] = _uuid(nullable=True)
    final_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Who confirms the final answer when it is not the requirement owner: the reviewer who
    # raised the question while reviewing the spec. See service.confirmer_of.
    confirmer_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))


class Answer(AuditedEntity, Base):
    __tablename__ = "answers"
    __table_args__ = ({"schema": SCHEMA},)

    question_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{SCHEMA}.questions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    author_id: Mapped[UUID] = _uuid()
    body: Mapped[str] = mapped_column(Text, nullable=False)
    selected_option: Mapped[str | None] = mapped_column(String(300))
    is_accepted: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    # The assignee started from an AI draft ("Help me write with AI") and submitted it.
    ai_assisted: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")


class QuestionReopen(AuditedEntity, Base):
    """Each time the requirement owner sent a question back to its assignee, and why
    (created_by / created_at say who and when)."""

    __tablename__ = "question_reopens"
    __table_args__ = ({"schema": SCHEMA},)

    question_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{SCHEMA}.questions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    from_status: Mapped[str | None] = mapped_column(String(20))
    reason: Mapped[str] = mapped_column(Text, nullable=False)


class Decision(AuditedEntity, Base):
    __tablename__ = "decisions"
    __table_args__ = (UniqueConstraint("requirement_id", "number"), {"schema": SCHEMA})

    requirement_id: Mapped[UUID] = _uuid(index=True)
    project_id: Mapped[UUID] = _uuid(index=True)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    key: Mapped[str] = mapped_column(String(20), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    decision: Mapped[str] = mapped_column(Text, nullable=False)
    rationale: Mapped[str | None] = mapped_column(Text)
    decided_by: Mapped[UUID] = _uuid()
    conflict_id: Mapped[UUID | None] = _uuid(nullable=True)
    question_ids: Mapped[list[UUID]] = mapped_column(
        ARRAY(PG_UUID(as_uuid=True)), nullable=False, server_default="{}"
    )
    affected_item_ids: Mapped[list[UUID]] = mapped_column(
        ARRAY(PG_UUID(as_uuid=True)), nullable=False, server_default="{}"
    )


class Conflict(AuditedEntity, Base):
    """A problem across the answers: two or more disagree ("conflict", settled by a recorded human
    decision), or a confirmed answer leaves a decision open ("undecided", settled by a follow-up
    question). The Answer Checker raises both as warnings a person may dismiss with a reason."""

    __tablename__ = "conflicts"
    __table_args__ = (
        CheckConstraint("status IN ('open', 'resolved', 'dismissed')", name="status"),
        CheckConstraint("kind IN ('conflict', 'undecided')", name="kind"),
        {"schema": SCHEMA},
    )

    requirement_id: Mapped[UUID] = _uuid(index=True)
    project_id: Mapped[UUID] = _uuid(index=True)
    kind: Mapped[str] = mapped_column(String(10), nullable=False, server_default="conflict")
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    positions: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, server_default="[]"
    )
    question_ids: Mapped[list[UUID]] = mapped_column(
        ARRAY(PG_UUID(as_uuid=True)), nullable=False, server_default="{}"
    )
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="open")
    origin: Mapped[str] = mapped_column(String(10), nullable=False)
    agent_run_id: Mapped[UUID | None] = _uuid(nullable=True)
    decision_id: Mapped[UUID | None] = _uuid(nullable=True)
    # Undecided points: the question the AI suggests asking, and the one that was sent.
    suggested_question: Mapped[str | None] = mapped_column(Text)
    follow_up_question_id: Mapped[UUID | None] = _uuid(nullable=True)
    resolution_note: Mapped[str | None] = mapped_column(Text)


class Comment(AuditedEntity, Base):
    __tablename__ = "comments"
    __table_args__ = (
        CheckConstraint(
            "entity_type IN ('requirement', 'item', 'question', 'answer', 'conflict')",
            name="entity_type",
        ),
        {"schema": SCHEMA},
    )

    requirement_id: Mapped[UUID] = _uuid(index=True)
    project_id: Mapped[UUID] = _uuid(index=True)
    entity_type: Mapped[str] = mapped_column(String(20), nullable=False)
    entity_id: Mapped[UUID] = _uuid(index=True)
    parent_id: Mapped[UUID | None] = mapped_column(
        ForeignKey(f"{SCHEMA}.comments.id", ondelete="CASCADE")
    )
    author_id: Mapped[UUID] = _uuid()
    body: Mapped[str] = mapped_column(Text, nullable=False)
    mentions: Mapped[list[UUID]] = mapped_column(
        ARRAY(PG_UUID(as_uuid=True)), nullable=False, server_default="{}"
    )
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
