"""policies: retire the payment / payroll and regulatory change templates

They can no longer be chosen for a new requirement. The rows stay, because requirements keep the
exact template version they were created with.

Revision ID: 0035
Revises: 0034
Create Date: 2026-12-27 12:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0035"
down_revision: str | None = "0034"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        UPDATE "policies".templates SET is_active = false, updated_at = now()
        WHERE code IN ('payment_workflow', 'regulatory_change') AND is_active
        """
    )


def downgrade() -> None:
    # The newest version of each becomes the active one again.
    op.execute(
        """
        UPDATE "policies".templates t SET is_active = true, updated_at = now()
        WHERE t.code IN ('payment_workflow', 'regulatory_change')
          AND t.version = (SELECT max(v.version) FROM "policies".templates v WHERE v.code = t.code)
        """
    )
