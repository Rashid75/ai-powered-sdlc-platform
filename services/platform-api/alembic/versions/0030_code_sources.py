"""code_sources: GitHub repositories of the existing system and their analyses (no code stored)

GitHub is the only source of existing-system code. The platform stores repository metadata, one
snapshot per analysed commit and per-file metadata (path, language, size, git blob SHA). It never
stores file contents: there is no column that could hold them.

(This migration replaced an earlier, never-deployed draft of 0030 that stored redacted contents
and supported local folder uploads.)

Revision ID: 0030
Revises: 0029
Create Date: 2026-12-22 18:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.shared.db.migration_helpers import create_module_schema, drop_module_schema

revision: str = "0030"
down_revision: str | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

S = "code_sources"


def _audited() -> list[sa.Column[object]]:
    return [
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column("updated_by", sa.UUID(), nullable=False),
    ]


def upgrade() -> None:
    create_module_schema(S)
    op.create_table(
        "repositories",
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("provider", sa.String(length=10), server_default="github", nullable=False),
        sa.Column("github_id", sa.BigInteger(), nullable=False),
        sa.Column("owner", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("full_name", sa.String(length=200), nullable=False),
        sa.Column("visibility", sa.String(length=10), nullable=False),
        sa.Column("installation_id", sa.BigInteger(), nullable=True),
        sa.Column("default_branch", sa.String(length=200), nullable=False),
        sa.Column("tracked_branch", sa.String(length=200), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="connected", nullable=False),
        sa.Column("latest_commit_sha", sa.String(length=40), nullable=True),
        sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("disconnected_at", sa.DateTime(timezone=True), nullable=True),
        *_audited(),
        sa.CheckConstraint("provider IN ('github')", name=op.f("ck_repositories_provider")),
        sa.CheckConstraint(
            "status IN ('connected', 'access_revoked', 'disconnected')",
            name=op.f("ck_repositories_status"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_repositories")),
        schema=S,
    )
    op.create_index(
        op.f("ix_code_sources_repositories_project_id"), "repositories", ["project_id"], schema=S
    )
    op.create_index(
        "uq_repositories_project_github_id",
        "repositories",
        ["project_id", "github_id"],
        unique=True,
        schema=S,
        postgresql_where=sa.text("status <> 'disconnected'"),
    )
    op.create_table(
        "snapshots",
        sa.Column("repository_id", sa.UUID(), nullable=False),
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("commit_sha", sa.String(length=40), nullable=False),
        sa.Column("commit_date", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ref", sa.String(length=200), nullable=False),
        sa.Column("mode", sa.String(length=12), server_default="full", nullable=False),
        sa.Column("base_snapshot_id", sa.UUID(), nullable=True),
        sa.Column("status", sa.String(length=10), server_default="queued", nullable=False),
        sa.Column("file_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("total_bytes", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("skipped", postgresql.JSONB(), server_default="{}", nullable=False),
        sa.Column("redactions", postgresql.JSONB(), server_default="{}", nullable=False),
        sa.Column("languages", postgresql.JSONB(), server_default="{}", nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
        *_audited(),
        sa.CheckConstraint("mode IN ('full', 'incremental')", name=op.f("ck_snapshots_mode")),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'failed', 'cancelled')",
            name=op.f("ck_snapshots_status"),
        ),
        sa.ForeignKeyConstraint(
            ["repository_id"],
            [f"{S}.repositories.id"],
            name=op.f("fk_snapshots_repository_id_repositories"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_snapshots")),
        schema=S,
    )
    op.create_index(
        op.f("ix_code_sources_snapshots_repository_id"), "snapshots", ["repository_id"], schema=S
    )
    op.create_index(
        op.f("ix_code_sources_snapshots_project_id"), "snapshots", ["project_id"], schema=S
    )
    op.create_table(
        "files",
        sa.Column("snapshot_id", sa.UUID(), nullable=False),
        sa.Column("path", sa.String(length=400), nullable=False),
        sa.Column("language", sa.String(length=30), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("blob_sha", sa.String(length=40), nullable=False),
        sa.Column("redactions", sa.Integer(), server_default="0", nullable=False),
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            [f"{S}.snapshots.id"],
            name=op.f("fk_files_snapshot_id_snapshots"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_files")),
        sa.UniqueConstraint("snapshot_id", "path", name=op.f("uq_files_snapshot_id_path")),
        schema=S,
    )
    op.create_index(op.f("ix_code_sources_files_snapshot_id"), "files", ["snapshot_id"], schema=S)


def downgrade() -> None:
    # Only metadata lives here (no code). Connections, analyses and disconnections stay in the
    # audit trail.
    drop_module_schema(S)
