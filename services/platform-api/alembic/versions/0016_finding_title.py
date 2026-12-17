"""findings: short title for the AI analysis screen

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-16 12:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Nullable: existing findings keep only their text; the UI falls back to it.
    op.add_column(
        "findings", sa.Column("title", sa.String(length=200), nullable=True), schema="requirements"
    )


def downgrade() -> None:
    op.drop_column("findings", "title", schema="requirements")
