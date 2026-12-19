from datetime import datetime
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, DateTime, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.db.base import AuditedEntity, Base, Timestamps, UUIDPrimaryKey

SCHEMA = "workflows"


class Transition(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "transitions"
    __table_args__ = ({"schema": SCHEMA},)

    requirement_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    from_stage: Mapped[str] = mapped_column(String(20), nullable=False)
    to_stage: Mapped[str] = mapped_column(String(20), nullable=False)
    from_status: Mapped[str] = mapped_column(String(20), nullable=False)
    to_status: Mapped[str] = mapped_column(String(20), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)


class Review(AuditedEntity, Base):
    """A review ('review', Validate stage) or sign-off ('signoff', Approve stage) request for
    one role on one version."""

    __tablename__ = "reviews"
    __table_args__ = (
        CheckConstraint(
            "decision IN ('pending', 'approved', 'changes_requested', 'rejected', 'cancelled')",
            name="decision",
        ),
        CheckConstraint("kind IN ('review', 'signoff')", name="kind"),
        {"schema": SCHEMA},
    )

    requirement_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    project_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    version_label: Mapped[str] = mapped_column(String(10), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    kind: Mapped[str] = mapped_column(String(10), nullable=False, server_default="signoff")
    checklist: Mapped[list[str]] = mapped_column(JSONB, nullable=False, server_default="[]")
    role: Mapped[str] = mapped_column(String(40), nullable=False)
    reviewer_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    decision: Mapped[str] = mapped_column(String(20), nullable=False, server_default="pending")
    comment: Mapped[str | None] = mapped_column(Text)
    mfa_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    auth_method: Mapped[str | None] = mapped_column(String(20))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Handoff(AuditedEntity, Base):
    __tablename__ = "handoffs"
    __table_args__ = ({"schema": SCHEMA},)

    requirement_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    project_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    version_label: Mapped[str] = mapped_column(String(10), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)


class ChangeRequest(AuditedEntity, Base):
    """One change a reviewer or approver asked for ("Request changes"): each line of their
    comment becomes a checklist item the editor ticks off, with a note of what was changed."""

    __tablename__ = "change_requests"
    __table_args__ = (
        CheckConstraint("status IN ('open', 'done')", name="status"),
        {"schema": SCHEMA},
    )

    requirement_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    project_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    review_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    version_label: Mapped[str] = mapped_column(String(10), nullable=False)
    stage: Mapped[str] = mapped_column(String(10), nullable=False)  # review | signoff
    text: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="open")
    resolution: Mapped[str | None] = mapped_column(Text)
    resolved_by: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
