"""answers: AI-assisted flag; questions: reopen history

"Help me write with AI" drafts an answer from the assignee's notes and the requirement; the
assignee edits and submits it, and answers.ai_assisted records that. question_reopens keeps
each time the requirement owner sent a question back to its assignee, and why; reasons that
earlier builds posted as "Reopened: ..." comments move into it.

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-18 16:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0021"
down_revision: str | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "answers",
        sa.Column("ai_assisted", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        schema="stakeholders",
    )
    op.create_table(
        "question_reopens",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("uuidv7()"),
        ),
        sa.Column(
            "question_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("stakeholders.questions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("from_status", sa.String(20)),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("updated_by", postgresql.UUID(as_uuid=True), nullable=False),
        schema="stakeholders",
    )
    op.create_index(
        "ix_stakeholders_question_reopens_question_id",
        "question_reopens",
        ["question_id"],
        schema="stakeholders",
    )
    # Reopen reasons used to be posted in the question's discussion as "Reopened: <reason>"
    # (the reason starts at character 11).
    op.execute(
        """
        INSERT INTO stakeholders.question_reopens
            (id, question_id, from_status, reason, created_at, updated_at, created_by, updated_by)
        SELECT c.id, c.entity_id, NULL, substr(c.body, 11), c.created_at,
               c.created_at, c.author_id, c.author_id
        FROM stakeholders.comments c
        JOIN stakeholders.questions q ON q.id = c.entity_id
        WHERE c.entity_type = 'question' AND c.body LIKE 'Reopened: %'
        """
    )
    op.execute(
        """
        DELETE FROM stakeholders.comments c
        USING stakeholders.question_reopens r
        WHERE r.id = c.id AND c.entity_type = 'question' AND c.body LIKE 'Reopened: %'
        """
    )


def downgrade() -> None:
    op.drop_table("question_reopens", schema="stakeholders")
    op.drop_column("answers", "ai_assisted", schema="stakeholders")
