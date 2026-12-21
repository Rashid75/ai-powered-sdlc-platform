"""projects: soft delete

Deleting a project hides it from everyone and blocks every action in it, but keeps all of its
records and audit history (retention). An administrator can restore it. Who deleted it, when
and why are stored on the project and in the audit trail.

Revision ID: 0026
Revises: 0025
Create Date: 2026-12-21 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0026"
down_revision: str | None = "0025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

T, S = "projects", "projects"


def upgrade() -> None:
    op.add_column(T, sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True), schema=S)
    op.add_column(T, sa.Column("deleted_by", sa.UUID(), nullable=True), schema=S)
    op.add_column(T, sa.Column("delete_reason", sa.Text(), nullable=True), schema=S)
    op.drop_constraint(op.f("ck_projects_status"), T, schema=S, type_="check")
    op.create_check_constraint(
        op.f("ck_projects_status"), T, "status IN ('active','archived','deleted')", schema=S
    )


def downgrade() -> None:
    # Deleted projects come back as archived: hidden by default, read-only, nothing lost.
    op.execute("UPDATE projects.projects SET status = 'archived' WHERE status = 'deleted'")
    op.drop_constraint(op.f("ck_projects_status"), T, schema=S, type_="check")
    op.create_check_constraint(
        op.f("ck_projects_status"), T, "status IN ('active','archived')", schema=S
    )
    for column in ("delete_reason", "deleted_by", "deleted_at"):
        op.drop_column(T, column, schema=S)
