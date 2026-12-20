"""stakeholders: answer checks; ai: the answer_check task

The Answer Checker replaces the Stakeholder Analyst. It compares the confirmed answers and
stores two kinds of warning in stakeholders.conflicts: answers that contradict each other
("conflict") and answers that leave a decision open ("undecided"). A person decides, asks a
follow-up question or dismisses each with a reason. The AI route moves to the new task name.

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-20 16:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0024"
down_revision: str | None = "0023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

T, S = "conflicts", "stakeholders"


def _rename(old: str, new: str) -> None:
    op.execute(
        sa.text("UPDATE ai_providers.task_routes SET task = :new WHERE task = :old").bindparams(
            old=old, new=new
        )
    )


def upgrade() -> None:
    op.add_column(
        T,
        sa.Column("kind", sa.String(length=10), server_default="conflict", nullable=False),
        schema=S,
    )
    op.add_column(T, sa.Column("suggested_question", sa.Text(), nullable=True), schema=S)
    op.add_column(T, sa.Column("follow_up_question_id", sa.UUID(), nullable=True), schema=S)
    op.add_column(T, sa.Column("resolution_note", sa.Text(), nullable=True), schema=S)
    op.create_check_constraint(
        op.f("ck_conflicts_kind"), T, "kind IN ('conflict', 'undecided')", schema=S
    )
    op.drop_constraint(op.f("ck_conflicts_status"), T, schema=S, type_="check")
    op.create_check_constraint(
        op.f("ck_conflicts_status"), T, "status IN ('open', 'resolved', 'dismissed')", schema=S
    )
    _rename("stakeholder_analysis", "answer_check")


def downgrade() -> None:
    _rename("answer_check", "stakeholder_analysis")
    op.execute("DELETE FROM stakeholders.conflicts WHERE kind = 'undecided'")
    op.execute("UPDATE stakeholders.conflicts SET status = 'resolved' WHERE status = 'dismissed'")
    op.drop_constraint(op.f("ck_conflicts_status"), T, schema=S, type_="check")
    op.create_check_constraint(
        op.f("ck_conflicts_status"), T, "status IN ('open', 'resolved')", schema=S
    )
    op.drop_constraint(op.f("ck_conflicts_kind"), T, schema=S, type_="check")
    for col in ("resolution_note", "follow_up_question_id", "suggested_question", "kind"):
        op.drop_column(T, col, schema=S)
