"""questions: one confirmed final answer; comments may reply to an answer

The AI drafts a final answer from the answers, their replies and the discussion
(final_draft_*); reviewers edit the draft and the requirement owner confirms it as the
question's final answer. Comments gain the 'answer' target so project members can reply to a
specific answer.

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-18 12:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0020"
down_revision: str | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_TARGETS = "entity_type IN ('requirement', 'item', 'question', 'conflict')"
NEW_TARGETS = "entity_type IN ('requirement', 'item', 'question', 'answer', 'conflict')"


DRAFT_COLUMNS = (
    "final_draft",
    "final_draft_open_points",
    "final_draft_contradictions",
    "final_draft_model",
    "final_draft_by",
    "final_draft_at",
    "final_draft_edited_by",
)


def upgrade() -> None:
    op.add_column(
        "questions", sa.Column("final_draft", sa.Text(), nullable=True), schema="stakeholders"
    )
    for name in ("final_draft_open_points", "final_draft_contradictions"):
        op.add_column(
            "questions",
            sa.Column(
                name,
                postgresql.JSONB(astext_type=sa.Text()),
                server_default="[]",
                nullable=False,
            ),
            schema="stakeholders",
        )
    op.add_column(
        "questions",
        sa.Column("final_draft_model", sa.String(length=100), nullable=True),
        schema="stakeholders",
    )
    for name in ("final_draft_by", "final_draft_edited_by"):
        op.add_column("questions", sa.Column(name, sa.UUID(), nullable=True), schema="stakeholders")
    op.add_column(
        "questions",
        sa.Column("final_draft_at", sa.DateTime(timezone=True), nullable=True),
        schema="stakeholders",
    )
    op.add_column(
        "questions", sa.Column("final_answer", sa.Text(), nullable=True), schema="stakeholders"
    )
    op.add_column(
        "questions",
        sa.Column("final_answer_ai_drafted", sa.Boolean(), nullable=True),
        schema="stakeholders",
    )
    op.add_column(
        "questions",
        sa.Column("final_confirmed_by", sa.UUID(), nullable=True),
        schema="stakeholders",
    )
    op.add_column(
        "questions",
        sa.Column("final_confirmed_at", sa.DateTime(timezone=True), nullable=True),
        schema="stakeholders",
    )
    # Questions confirmed before this change keep their accepted answer as the final answer.
    op.execute(
        """
        UPDATE stakeholders.questions q
           SET final_answer = a.body, final_answer_ai_drafted = false,
               final_confirmed_by = q.updated_by, final_confirmed_at = q.updated_at
          FROM stakeholders.answers a
         WHERE a.question_id = q.id AND a.is_accepted AND q.status = 'confirmed'
        """
    )
    op.drop_constraint(
        op.f("ck_comments_entity_type"), "comments", schema="stakeholders", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_comments_entity_type"), "comments", NEW_TARGETS, schema="stakeholders"
    )


def downgrade() -> None:
    op.execute("DELETE FROM stakeholders.comments WHERE entity_type = 'answer'")
    op.drop_constraint(
        op.f("ck_comments_entity_type"), "comments", schema="stakeholders", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_comments_entity_type"), "comments", OLD_TARGETS, schema="stakeholders"
    )
    for column in ("final_confirmed_at", "final_confirmed_by", "final_answer_ai_drafted"):
        op.drop_column("questions", column, schema="stakeholders")
    op.drop_column("questions", "final_answer", schema="stakeholders")
    for column in DRAFT_COLUMNS:
        op.drop_column("questions", column, schema="stakeholders")
