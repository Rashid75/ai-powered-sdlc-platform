from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.db.base import AuditedEntity, Base

SCHEMA = "integrations"


class JiraConnection(AuditedEntity, Base):
    __tablename__ = "jira_connections"
    __table_args__ = (
        CheckConstraint("mode IN ('simulated', 'live')", name="mode"),
        {"schema": SCHEMA},
    )

    project_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, unique=True)
    mode: Mapped[str] = mapped_column(String(10), nullable=False, server_default="simulated")
    base_url: Mapped[str | None] = mapped_column(String(300))
    jira_project_key: Mapped[str] = mapped_column(String(20), nullable=False)
    account_email: Mapped[str | None] = mapped_column(String(320))
    secret_ref: Mapped[str | None] = mapped_column(String(40))
    epic_issue_type: Mapped[str] = mapped_column(String(40), nullable=False, server_default="Epic")
    story_issue_type: Mapped[str] = mapped_column(
        String(40), nullable=False, server_default="Story"
    )
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")


class ExternalLink(AuditedEntity, Base):
    """One external issue <-> one requirement (item_id NULL, the epic) or one item."""

    __tablename__ = "external_links"
    __table_args__ = (
        UniqueConstraint("system", "external_key"),
        Index(
            "uq_external_links_item",
            "system",
            "item_id",
            unique=True,
            postgresql_where="item_id IS NOT NULL",
        ),
        Index(
            "uq_external_links_requirement",
            "system",
            "requirement_id",
            unique=True,
            postgresql_where="item_id IS NULL",
        ),
        {"schema": SCHEMA},
    )

    project_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    requirement_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    item_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    system: Mapped[str] = mapped_column(String(20), nullable=False, server_default="jira")
    external_key: Mapped[str] = mapped_column(String(50), nullable=False)
    url: Mapped[str | None] = mapped_column(String(500))
    direction: Mapped[str] = mapped_column(String(10), nullable=False)  # pushed | imported


class SyncJob(AuditedEntity, Base):
    __tablename__ = "sync_jobs"
    __table_args__ = (
        UniqueConstraint("requirement_id", "version_label"),
        CheckConstraint("status IN ('running', 'succeeded', 'partial', 'failed')", name="status"),
        {"schema": SCHEMA},
    )

    project_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    requirement_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    version_label: Mapped[str] = mapped_column(String(10), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    summary: Mapped[str | None] = mapped_column(Text)


class SyncJobItem(AuditedEntity, Base):
    __tablename__ = "sync_job_items"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'created', 'linked', 'failed')", name="status"),
        {"schema": SCHEMA},
    )

    job_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{SCHEMA}.sync_jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    item_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    kind: Mapped[str] = mapped_column(String(10), nullable=False)  # epic | story
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="pending")
    external_key: Mapped[str | None] = mapped_column(String(50))
    error: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
