"""requirements: findings against the existing system

The Requirement Analyst now also checks a requirement against the project's other requirements
(approved ones describe the current system, the rest are in progress). It can report four new
kinds of finding: conflict, duplicate, impact, reuse and dependency. Each must cite the requirements
or items it is based on; the citations are stored on the finding. It also reports unresolved
business decisions (kind decision).

Revision ID: 0027
Revises: 0026
Create Date: 2026-12-22 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0027"
down_revision: str | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

T, S = "findings", "requirements"
OLD = "'gap','ambiguity','assumption','scope_question','risk'"
NEW = OLD + ",'conflict','duplicate','impact','reuse','dependency','decision'"


def upgrade() -> None:
    op.add_column(T, sa.Column("citations", JSONB(), nullable=False, server_default="[]"), schema=S)
    op.drop_constraint(op.f("ck_findings_kind"), T, schema=S, type_="check")
    op.create_check_constraint(op.f("ck_findings_kind"), T, f"kind IN ({NEW})", schema=S)


def downgrade() -> None:
    # The new kinds have no older kind to map to; they are removed with the feature.
    op.execute(
        "DELETE FROM requirements.findings "
        "WHERE kind IN ('conflict','duplicate','impact','reuse','dependency','decision')"
    )
    op.drop_constraint(op.f("ck_findings_kind"), T, schema=S, type_="check")
    op.create_check_constraint(op.f("ck_findings_kind"), T, f"kind IN ({OLD})", schema=S)
    op.drop_column(T, "citations", schema=S)
