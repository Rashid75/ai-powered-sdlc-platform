"""workflows: change requests

Each line of a "Request changes" comment (review or sign-off) becomes a checklist item. The
requirement editor ticks each off with a note of what changed before sending for review again.

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-19 09:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0023"
down_revision: str | None = "0022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "change_requests",
        sa.Column("requirement_id", sa.UUID(), nullable=False),
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("review_id", sa.UUID(), nullable=False),
        sa.Column("version_label", sa.String(length=10), nullable=False),
        sa.Column("stage", sa.String(length=10), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=10), server_default="open", nullable=False),
        sa.Column("resolution", sa.Text(), nullable=True),
        sa.Column("resolved_by", sa.UUID(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.CheckConstraint("status IN ('open', 'done')", name=op.f("ck_change_requests_status")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_change_requests")),
        schema="workflows",
    )
    for col in ("project_id", "requirement_id", "review_id"):
        op.create_index(
            op.f(f"ix_workflows_change_requests_{col}"),
            "change_requests",
            [col],
            unique=False,
            schema="workflows",
        )


def downgrade() -> None:
    op.drop_table("change_requests", schema="workflows")
