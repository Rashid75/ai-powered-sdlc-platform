from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.db.base import AuditedEntity, Base, Timestamps, UUIDPrimaryKey

SCHEMA = "requirements"
_FK = f"{SCHEMA}.requirements.id"


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class Requirement(AuditedEntity, Base):
    __tablename__ = "requirements"
    __table_args__ = (
        UniqueConstraint("project_id", "number"),
        CheckConstraint(
            _in(
                "stage",
                (
                    "intake",
                    "ai_analysis",
                    "stakeholders",
                    "discovery",
                    "consolidation",
                    "generation",
                    "validation",
                    "approval",
                    "handoff",
                ),
            ),
            name="stage",
        ),
        CheckConstraint(
            _in(
                "status",
                (
                    "draft",
                    "in_clarification",
                    "in_review",
                    "changes_requested",
                    "approved",
                    "rejected",
                ),
            ),
            name="status",
        ),
        CheckConstraint(_in("priority", ("low", "medium", "high", "critical")), name="priority"),
        {"schema": SCHEMA},
    )

    project_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    key: Mapped[str] = mapped_column(String(20), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    business_objective: Mapped[str | None] = mapped_column(Text)
    requirement_type: Mapped[str] = mapped_column(String(40), nullable=False)
    template_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    intake_channel: Mapped[str] = mapped_column(String(20), nullable=False)
    stage: Mapped[str] = mapped_column(String(20), nullable=False, server_default="intake")
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="draft")
    priority: Mapped[str] = mapped_column(String(10), nullable=False, server_default="medium")
    owner_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    target_release: Mapped[str | None] = mapped_column(String(60))
    due_date: Mapped[date | None] = mapped_column(Date)
    current_version_label: Mapped[str] = mapped_column(
        String(10), nullable=False, server_default="0.1"
    )
    baseline_version_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    is_locked: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    completeness: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    # Soft delete: hidden everywhere and closed to every action, but kept (with its key, history
    # and audit trail) so a project manager can restore it.
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_by: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    delete_reason: Mapped[str | None] = mapped_column(Text)


class RequirementItem(AuditedEntity, Base):
    __tablename__ = "items"
    __table_args__ = (
        UniqueConstraint("requirement_id", "item_type", "number"),
        CheckConstraint(
            _in(
                "confirmation_state",
                ("draft", "ai_suggestion", "stakeholder_confirmed", "approved", "rejected"),
            ),
            name="confirmation_state",
        ),
        {"schema": SCHEMA},
    )

    requirement_id: Mapped[UUID] = mapped_column(
        ForeignKey(_FK, ondelete="CASCADE"), nullable=False, index=True
    )
    item_type: Mapped[str] = mapped_column(String(30), nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    key: Mapped[str] = mapped_column(String(20), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    body: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    section: Mapped[str | None] = mapped_column(String(50))
    priority: Mapped[str | None] = mapped_column(String(10))
    confirmation_state: Mapped[str] = mapped_column(String(30), nullable=False)
    origin: Mapped[str] = mapped_column(String(20), nullable=False)
    parent_id: Mapped[UUID | None] = mapped_column(
        ForeignKey(f"{SCHEMA}.items.id", ondelete="CASCADE"), index=True
    )
    agent_run_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    confidence: Mapped[float | None] = mapped_column(Float)
    confirmed_by: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmation_note: Mapped[str | None] = mapped_column(Text)
    rejected_reason: Mapped[str | None] = mapped_column(Text)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")


class ItemSource(UUIDPrimaryKey, Timestamps, Base):
    """Provenance of an item: where the statement came from."""

    __tablename__ = "item_sources"
    __table_args__ = ({"schema": SCHEMA},)

    item_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{SCHEMA}.items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_type: Mapped[str] = mapped_column(String(20), nullable=False)
    source_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    reference: Mapped[str] = mapped_column(String(300), nullable=False)
    excerpt: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)


FINDING_KINDS = (
    "gap",
    "ambiguity",
    "assumption",
    "scope_question",
    "risk",
    # Against the existing system: each cites the requirements or items it is based on.
    "conflict",
    "duplicate",
    "impact",
    "reuse",
    "dependency",
    # A business choice nobody has made yet (a fee "to be agreed", a limit without a value).
    "decision",
)


class Finding(AuditedEntity, Base):
    """Gap, ambiguity, assumption, scope question or risk found by analysis or a reviewer."""

    __tablename__ = "findings"
    __table_args__ = (
        CheckConstraint(
            _in("kind", FINDING_KINDS),
            name="kind",
        ),
        CheckConstraint(_in("status", ("open", "resolved", "dismissed")), name="status"),
        {"schema": SCHEMA},
    )

    requirement_id: Mapped[UUID] = mapped_column(
        ForeignKey(_FK, ondelete="CASCADE"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    title: Mapped[str | None] = mapped_column(String(200))
    text: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(String(10), nullable=False, server_default="medium")
    section: Mapped[str | None] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="open")
    origin: Mapped[str] = mapped_column(String(20), nullable=False)
    agent_run_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    question_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    resolution_note: Mapped[str | None] = mapped_column(Text)
    # [{ref, requirement_id, requirement_key, title, status}] for existing-system findings.
    citations: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, server_default="[]"
    )


class RequirementVersion(AuditedEntity, Base):
    """Snapshot of a requirement and its items. Approved versions are immutable baselines."""

    __tablename__ = "versions"
    __table_args__ = (
        UniqueConstraint("requirement_id", "label"),
        CheckConstraint(
            _in("status", ("draft", "in_approval", "approved", "superseded")), name="status"
        ),
        {"schema": SCHEMA},
    )

    requirement_id: Mapped[UUID] = mapped_column(
        ForeignKey(_FK, ondelete="CASCADE"), nullable=False, index=True
    )
    label: Mapped[str] = mapped_column(String(10), nullable=False)
    major: Mapped[int] = mapped_column(Integer, nullable=False)
    minor: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    change_reason: Mapped[str | None] = mapped_column(Text)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TraceLink(AuditedEntity, Base):
    __tablename__ = "trace_links"
    __table_args__ = (
        UniqueConstraint("from_item_id", "target_kind", "target_item_id", "target_ref"),
        {"schema": SCHEMA},
    )

    requirement_id: Mapped[UUID] = mapped_column(
        ForeignKey(_FK, ondelete="CASCADE"), nullable=False, index=True
    )
    from_item_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{SCHEMA}.items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    target_kind: Mapped[str] = mapped_column(String(20), nullable=False)
    target_item_id: Mapped[UUID | None] = mapped_column(
        ForeignKey(f"{SCHEMA}.items.id", ondelete="CASCADE")
    )
    target_ref: Mapped[str | None] = mapped_column(String(200))
    link_type: Mapped[str] = mapped_column(String(20), nullable=False)


class QualityReport(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "quality_reports"
    __table_args__ = ({"schema": SCHEMA},)

    requirement_id: Mapped[UUID] = mapped_column(
        ForeignKey(_FK, ondelete="CASCADE"), nullable=False, index=True
    )
    version_label: Mapped[str] = mapped_column(String(10), nullable=False)
    overall_score: Mapped[int] = mapped_column(Integer, nullable=False)
    dimensions: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    issues: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    agent_run_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    created_by: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
