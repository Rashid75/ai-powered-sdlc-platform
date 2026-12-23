"""code_sources: code index (structure with file and line references, never code), incremental
analysis counts, webhook delivery log and retention marker

Additive only. The index holds names and references extracted from the code (classes, functions,
API routes, database entities, business-rule constants, dependencies) so the Requirement Analyst
can cite exact files and lines at an exact commit. No column holds file contents or snippets;
a constant's value is kept only when it is a number, a boolean or a short word.

Revision ID: 0032
Revises: 0031
Create Date: 2026-12-22 22:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0032"
down_revision: str | None = "0031"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

S = "code_sources"


def upgrade() -> None:
    for name in ("changed_files", "reused_files", "deleted_files"):
        op.add_column(
            "snapshots",
            sa.Column(name, sa.Integer(), server_default="0", nullable=False),
            schema=S,
        )
    op.add_column(
        "snapshots",
        sa.Column(
            "index_stats",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        schema=S,
    )
    op.add_column(
        "snapshots",
        sa.Column("details_purged_at", sa.DateTime(timezone=True), nullable=True),
        schema=S,
    )
    op.create_table(
        "symbols",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("snapshot_id", sa.UUID(), nullable=False),
        sa.Column("path", sa.String(length=400), nullable=False),
        sa.Column("line", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=12), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("detail", sa.String(length=200), nullable=True),
        sa.Column("language", sa.String(length=30), nullable=False),
        sa.CheckConstraint(
            "kind IN ('class', 'function', 'route', 'entity', 'rule')",
            name=op.f("ck_symbols_kind"),
        ),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            [f"{S}.snapshots.id"],
            name=op.f("fk_symbols_snapshot_id_snapshots"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_symbols")),
        schema=S,
    )
    op.create_index(
        "ix_code_sources_symbols_snapshot_kind", "symbols", ["snapshot_id", "kind"], schema=S
    )
    op.create_table(
        "dependencies",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("snapshot_id", sa.UUID(), nullable=False),
        sa.Column("manifest_path", sa.String(length=400), nullable=False),
        sa.Column("ecosystem", sa.String(length=12), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("version", sa.String(length=100), nullable=True),
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            [f"{S}.snapshots.id"],
            name=op.f("fk_dependencies_snapshot_id_snapshots"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dependencies")),
        schema=S,
    )
    op.create_index(
        "ix_code_sources_dependencies_snapshot_id", "dependencies", ["snapshot_id"], schema=S
    )
    op.create_table(
        "webhook_deliveries",
        sa.Column("delivery_id", sa.String(length=64), nullable=False),
        sa.Column("event", sa.String(length=40), nullable=False),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("delivery_id", name=op.f("pk_webhook_deliveries")),
        schema=S,
    )


def downgrade() -> None:
    op.drop_table("webhook_deliveries", schema=S)
    op.drop_table("dependencies", schema=S)
    op.drop_table("symbols", schema=S)
    for name in (
        "details_purged_at",
        "index_stats",
        "deleted_files",
        "reused_files",
        "changed_files",
    ):
        op.drop_column("snapshots", name, schema=S)
