"""documents: project-level "Current system" documentation

A document can now belong to the project itself (requirement_id is NULL) instead of one requirement:
policies, process guides and system specs that describe how things work today. Its accepted
statements are not turned into items; the Requirement Analyst checks new requirements against them.
The same file can be attached once per project.

Revision ID: 0028
Revises: 0027
Create Date: 2026-12-22 14:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0028"
down_revision: str | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

S = "documents"


def upgrade() -> None:
    op.alter_column("documents", "requirement_id", nullable=True, schema=S)
    op.alter_column("statements", "requirement_id", nullable=True, schema=S)
    op.create_index(
        "uq_documents_project_sha256",
        "documents",
        ["project_id", "sha256"],
        unique=True,
        schema=S,
        postgresql_where=sa.text("requirement_id IS NULL"),
    )


def downgrade() -> None:
    # Project-level documents have no requirement to fall back to: they are removed (blobs and
    # statements cascade). Their upload and review stay in the audit trail.
    op.execute("DELETE FROM documents.documents WHERE requirement_id IS NULL")
    op.drop_index("uq_documents_project_sha256", table_name="documents", schema=S)
    op.alter_column("statements", "requirement_id", nullable=False, schema=S)
    op.alter_column("documents", "requirement_id", nullable=False, schema=S)
