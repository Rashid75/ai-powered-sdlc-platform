"""requirements: soft delete

Deleting a requirement hides it from every list, search and AI check and closes it to every
action, but keeps its key, versions, items and audit history (retention). A project manager can
restore it. Who deleted it, when and why are stored on the requirement and in the audit trail.

Revision ID: 0029
Revises: 0028
Create Date: 2026-12-22 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0029"
down_revision: str | None = "0028"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

T, S = "requirements", "requirements"


def upgrade() -> None:
    op.add_column(T, sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True), schema=S)
    op.add_column(T, sa.Column("deleted_by", sa.UUID(), nullable=True), schema=S)
    op.add_column(T, sa.Column("delete_reason", sa.Text(), nullable=True), schema=S)


def downgrade() -> None:
    # Deleted requirements come back as live ones: nothing is lost, and the audit trail still
    # records that they were deleted.
    for column in ("delete_reason", "deleted_by", "deleted_at"):
        op.drop_column(T, column, schema=S)
