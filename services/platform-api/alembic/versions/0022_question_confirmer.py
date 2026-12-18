"""questions: who confirms the final answer

questions.confirmer_id is the reviewer who raised a question while reviewing the spec ("Report
missing"): they confirm its final answer instead of the requirement owner. Null means the
default rule (the requirement owner, never the person who answered).

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-18 18:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0022"
down_revision: str | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "questions",
        sa.Column("confirmer_id", postgresql.UUID(as_uuid=True)),
        schema="stakeholders",
    )
    # Questions reviewers raised so far: their rationale is "[issue type] what is missing".
    op.execute(
        """
        UPDATE stakeholders.questions
        SET confirmer_id = created_by
        WHERE rationale ~ '^\\[(missing_requirement|unclear_rule|conflict|other)\\] '
        """
    )


def downgrade() -> None:
    op.drop_column("questions", "confirmer_id", schema="stakeholders")
