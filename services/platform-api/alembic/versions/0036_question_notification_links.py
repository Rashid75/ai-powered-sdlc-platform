"""notifications: links about a question open that question

Notifications sent before this change opened the list of questions. New ones already carry the
question's own address.

Revision ID: 0036
Revises: 0035
Create Date: 2026-12-27 16:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0036"
down_revision: str | None = "0035"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        UPDATE "notifications".notifications SET link = link || '&q=' || entity_id
        WHERE entity_type = 'question' AND entity_id IS NOT NULL AND link LIKE '%?tab=questions'
        """
    )


def downgrade() -> None:
    op.execute(
        """
        UPDATE "notifications".notifications SET link = split_part(link, '&q=', 1)
        WHERE entity_type = 'question' AND link LIKE '%?tab=questions&q=%'
        """
    )
