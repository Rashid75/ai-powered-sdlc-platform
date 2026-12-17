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
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.db.base import AuditedEntity, Base, Timestamps, UUIDPrimaryKey

SCHEMA = "ai_providers"
CLASSIFICATIONS = "('internal', 'confidential', 'restricted')"


class Provider(AuditedEntity, Base):
    __tablename__ = "providers"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('local_heuristic', 'anthropic', 'openai_compatible')", name="kind"
        ),
        CheckConstraint(f"max_classification IN {CLASSIFICATIONS}", name="max_classification"),
        {"schema": SCHEMA},
    )

    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    base_url: Mapped[str | None] = mapped_column(String(300))
    secret_ref: Mapped[str | None] = mapped_column(String(40))
    data_residency: Mapped[str] = mapped_column(String(100), nullable=False)
    # Highest project data classification this provider may receive.
    max_classification: Mapped[str] = mapped_column(String(20), nullable=False)
    classification_justification: Mapped[str | None] = mapped_column(Text)
    inference_geo: Mapped[str | None] = mapped_column(String(20))
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    notes: Mapped[str | None] = mapped_column(Text)


class AIModel(AuditedEntity, Base):
    __tablename__ = "models"
    __table_args__ = (UniqueConstraint("provider_id", "model_id"), {"schema": SCHEMA})

    provider_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{SCHEMA}.providers.id", ondelete="CASCADE"), nullable=False
    )
    model_id: Mapped[str] = mapped_column(String(100), nullable=False)
    display_name: Mapped[str] = mapped_column(String(100), nullable=False)
    effort: Mapped[str | None] = mapped_column(String(10))
    max_output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="16000")
    input_cost_per_mtok: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), nullable=False, server_default="0"
    )
    output_cost_per_mtok: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), nullable=False, server_default="0"
    )
    # Server-side refusal fallback may route a request to another model of the same provider.
    # Off by default: the fallback model must also be approved by the model governance owner.
    allow_refusal_fallback: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")


class TaskRoute(AuditedEntity, Base):
    __tablename__ = "task_routes"
    __table_args__ = ({"schema": SCHEMA},)

    task: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    model_pk: Mapped[UUID] = mapped_column(
        ForeignKey(f"{SCHEMA}.models.id", ondelete="RESTRICT"), nullable=False
    )
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")


class UsageRecord(UUIDPrimaryKey, Timestamps, Base):
    """One model call. Never stores prompts or outputs (those live with the agent run)."""

    __tablename__ = "usage"
    __table_args__ = (
        CheckConstraint("status IN ('ok', 'error', 'refused', 'blocked')", name="status"),
        {"schema": SCHEMA},
    )

    agent_run_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True), index=True)
    project_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True), index=True)
    task: Mapped[str] = mapped_column(String(40), nullable=False)
    provider_kind: Mapped[str] = mapped_column(String(20), nullable=False)
    model_id: Mapped[str] = mapped_column(String(100), nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), nullable=False, server_default="0")
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    status: Mapped[str] = mapped_column(String(10), nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(60))
    created_by: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)


class Budget(AuditedEntity, Base):
    """Monthly token ceiling, platform-wide (project_id NULL) or per project."""

    __tablename__ = "budgets"
    __table_args__ = (
        UniqueConstraint("project_id", postgresql_nulls_not_distinct=True),
        {"schema": SCHEMA},
    )

    project_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    monthly_token_limit: Mapped[int] = mapped_column(Integer, nullable=False)


class ChangeRequest(AuditedEntity, Base):
    """A risky AI setting change waiting for a second administrator (four-eyes). Requested by
    ``created_by``; applied only when another administrator, with MFA, approves it."""

    __tablename__ = "change_requests"
    __table_args__ = (
        CheckConstraint(
            "action IN ('enable_provider', 'route_task', 'enable_fallback')", name="action"
        ),
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'cancelled')", name="status"
        ),
        {"schema": SCHEMA},
    )

    action: Mapped[str] = mapped_column(String(20), nullable=False)
    target_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    # What the approver is approving: the change and a snapshot of the provider settings it
    # was requested against. If those settings change, the request no longer applies.
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="pending")
    decided_by: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(Text)
