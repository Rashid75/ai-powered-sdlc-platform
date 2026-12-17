from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.db.base import AuditedEntity, Base, Timestamps, UUIDPrimaryKey

SCHEMA = "agents"


class AgentConfig(AuditedEntity, Base):
    """Admin switch per agent. Prompts and tools are code (reviewed, versioned), not data."""

    __tablename__ = "configs"
    __table_args__ = ({"schema": SCHEMA},)

    agent_key: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    notes: Mapped[str | None] = mapped_column(Text)


class AgentRun(AuditedEntity, Base):
    __tablename__ = "runs"
    __table_args__ = (
        CheckConstraint("status IN ('queued', 'running', 'succeeded', 'failed')", name="status"),
        {"schema": SCHEMA},
    )

    agent_key: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    requirement_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    project_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="queued")
    prompt_version: Mapped[str] = mapped_column(String(20), nullable=False)
    context_tools: Mapped[list[str]] = mapped_column(JSONB, nullable=False, server_default="[]")
    input_hash: Mapped[str | None] = mapped_column(String(64))
    provider_kind: Mapped[str | None] = mapped_column(String(20))
    provider_name: Mapped[str | None] = mapped_column(String(100))
    model_id: Mapped[str | None] = mapped_column(String(100))
    output: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    summary: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), nullable=False, server_default="0")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Evaluation(UUIDPrimaryKey, Timestamps, Base):
    """A person's rating of an agent run (feeds prompt and model evaluation)."""

    __tablename__ = "evaluations"
    __table_args__ = (
        CheckConstraint("rating BETWEEN 1 AND 5", name="rating"),
        {"schema": SCHEMA},
    )

    run_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{SCHEMA}.runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    rating: Mapped[int] = mapped_column(Integer, nullable=False)
    comment: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
