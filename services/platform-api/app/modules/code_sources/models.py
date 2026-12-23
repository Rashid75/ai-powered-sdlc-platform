"""GitHub repositories of the existing system and their analyses.

Storage policy: the platform never stores source code. These tables hold repository metadata,
one row per analysed commit, and per-file metadata (path, language, size, git blob SHA). File
contents are fetched from GitHub when needed, processed in memory or a temporary directory, and
discarded. There is deliberately no column that can hold file contents."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.db.base import AuditedEntity, Base, UUIDPrimaryKey

SCHEMA = "code_sources"


class Repository(AuditedEntity, Base):
    """A GitHub repository connected to a project. Disconnecting keeps the row and its analysis
    history; connecting the same repository again creates a new row."""

    __tablename__ = "repositories"
    __table_args__ = (
        CheckConstraint("provider IN ('github')", name="provider"),
        CheckConstraint("status IN ('connected', 'access_revoked', 'disconnected')", name="status"),
        CheckConstraint("auth_method IN ('app', 'pat', 'public')", name="auth_method"),
        Index(
            "uq_repositories_project_github_id",
            "project_id",
            "github_id",
            unique=True,
            postgresql_where=text("status <> 'disconnected'"),
        ),
        {"schema": SCHEMA},
    )

    project_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    provider: Mapped[str] = mapped_column(String(10), nullable=False, server_default="github")
    # GitHub's numeric id stays the same when a repository is renamed or moved.
    github_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    owner: Mapped[str] = mapped_column(String(100), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    visibility: Mapped[str] = mapped_column(String(10), nullable=False)
    # How the platform reaches it: always 'app' (a GitHub App installation linked to the project).
    # 'pat' and 'public' appear only on historical rows from the removed token option (0033).
    # The analysis and indexing code never looks at this: only the provider factory does.
    auth_method: Mapped[str] = mapped_column(String(10), nullable=False, server_default="app")
    # GitHub App installation that grants access (auth_method 'app').
    installation_id: Mapped[int | None] = mapped_column(BigInteger)
    default_branch: Mapped[str] = mapped_column(String(200), nullable=False)
    tracked_branch: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="connected")
    latest_commit_sha: Mapped[str | None] = mapped_column(String(40))
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    disconnected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Installation(AuditedEntity, Base):
    """A GitHub App installation (an account or organisation, and the repositories chosen on
    GitHub) linked to a project after the person who linked it proved on GitHub that they can
    use it. Holds no credential: installation tokens are minted when needed and never stored."""

    __tablename__ = "installations"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'revoked', 'unlinked')", name="status"),
        Index(
            "uq_installations_project_installation",
            "project_id",
            "installation_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
        {"schema": SCHEMA},
    )

    project_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    installation_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    account_login: Mapped[str] = mapped_column(String(100), nullable=False)
    account_type: Mapped[str] = mapped_column(String(20), nullable=False)
    account_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    repository_selection: Mapped[str] = mapped_column(String(10), nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="active")
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    unlinked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Snapshot(AuditedEntity, Base):
    """One analysis of one commit of a repository. Everything derived from code (file list, and
    from Phase B the index) belongs to a snapshot, so it traces back to an exact commit."""

    __tablename__ = "snapshots"
    __table_args__ = (
        CheckConstraint("mode IN ('full', 'incremental')", name="mode"),
        CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'failed', 'cancelled')", name="status"
        ),
        {"schema": SCHEMA},
    )

    repository_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{SCHEMA}.repositories.id"), nullable=False, index=True
    )
    project_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    commit_sha: Mapped[str] = mapped_column(String(40), nullable=False)
    commit_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ref: Mapped[str] = mapped_column(String(200), nullable=False)
    mode: Mapped[str] = mapped_column(String(12), nullable=False, server_default="full")
    base_snapshot_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="queued")
    file_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    total_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")
    skipped: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    redactions: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    languages: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    # A message safe to show: never file contents.
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Incremental analyses: files read from GitHub (new or changed, or refused before), files
    # whose metadata and index
    # were carried over unchanged from base_snapshot_id, and files that no longer exist.
    changed_files: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    reused_files: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    deleted_files: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    # Counts of what the index holds (routes, entities, rules, classes, functions, dependencies).
    index_stats: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    # Retention: the per-file metadata and index of old superseded analyses are deleted; the
    # analysis row itself (commit, counts, who and when) stays for traceability.
    details_purged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SnapshotFile(UUIDPrimaryKey, Base):
    """Metadata of one analysed file. ``blob_sha`` is git's object id of the file (the same value
    GitHub shows in its tree), so later commits can tell which files changed."""

    __tablename__ = "files"
    __table_args__ = (UniqueConstraint("snapshot_id", "path"), {"schema": SCHEMA})

    snapshot_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{SCHEMA}.snapshots.id", ondelete="CASCADE"), nullable=False, index=True
    )
    path: Mapped[str] = mapped_column(String(400), nullable=False)
    language: Mapped[str] = mapped_column(String(30), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    blob_sha: Mapped[str] = mapped_column(String(40), nullable=False)
    redactions: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")


class Symbol(UUIDPrimaryKey, Base):
    """One thing found in the code, with where it is: a class, function, API route, database
    entity or business-rule constant. Names and references only, never code. ``detail`` is a
    route's method and path, an entity's table, or a constant's value when it is a number, a
    boolean or a short word."""

    __tablename__ = "symbols"
    __table_args__ = (
        CheckConstraint("kind IN ('class', 'function', 'route', 'entity', 'rule')", name="kind"),
        Index("ix_code_sources_symbols_snapshot_kind", "snapshot_id", "kind"),
        {"schema": SCHEMA},
    )

    snapshot_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{SCHEMA}.snapshots.id", ondelete="CASCADE"), nullable=False
    )
    path: Mapped[str] = mapped_column(String(400), nullable=False)
    line: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(12), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    detail: Mapped[str | None] = mapped_column(String(200))
    language: Mapped[str] = mapped_column(String(30), nullable=False)


class Dependency(UUIDPrimaryKey, Base):
    """A third-party package a manifest declares (requirements.txt, package.json, pom.xml ...)."""

    __tablename__ = "dependencies"
    __table_args__ = ({"schema": SCHEMA},)

    snapshot_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{SCHEMA}.snapshots.id", ondelete="CASCADE"), nullable=False, index=True
    )
    manifest_path: Mapped[str] = mapped_column(String(400), nullable=False)
    ecosystem: Mapped[str] = mapped_column(String(12), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    version: Mapped[str | None] = mapped_column(String(100))


class WebhookDelivery(Base):
    """GitHub webhook deliveries already handled, so a replayed delivery is ignored."""

    __tablename__ = "webhook_deliveries"
    __table_args__ = ({"schema": SCHEMA},)

    delivery_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    event: Mapped[str] = mapped_column(String(40), nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
