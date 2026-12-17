"""ai_providers.change_requests: four-eyes approval for risky AI settings

Switching on an external provider, routing a task to an external model, or letting a model fall
back to another model wait here until a second administrator (with MFA) approves them.

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-17 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0019"
down_revision: str | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "change_requests",
        sa.Column("action", sa.String(length=20), nullable=False),
        sa.Column("target_id", sa.UUID(), nullable=False),
        sa.Column(
            "payload",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=10), server_default="pending", nullable=False),
        sa.Column("decided_by", sa.UUID(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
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
        sa.CheckConstraint(
            "action IN ('enable_provider', 'route_task', 'enable_fallback')",
            name=op.f("ck_change_requests_action"),
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'cancelled')",
            name=op.f("ck_change_requests_status"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_change_requests")),
        schema="ai_providers",
    )
    op.create_index(
        op.f("ix_ai_providers_change_requests_target_id"),
        "change_requests",
        ["target_id"],
        unique=False,
        schema="ai_providers",
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_ai_providers_change_requests_target_id"),
        table_name="change_requests",
        schema="ai_providers",
    )
    op.drop_table("change_requests", schema="ai_providers")
