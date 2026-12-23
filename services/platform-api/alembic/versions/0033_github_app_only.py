"""code_sources: GitHub App only (the temporary access-token option is removed)

New connections are always made through a GitHub App installation linked to the project, so the
column default becomes 'app'. Repositories still connected through the removed token option
('pat') or anonymously ('public') cannot be analysed any more: they are marked 'access_revoked'
so the page tells people to connect them again through the App. Their rows, analyses and audit
history stay, and the check constraint keeps the old values for those historical rows.

Revision ID: 0033
Revises: 0032
Create Date: 2026-12-23 12:00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0033"
down_revision: str | None = "0032"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

S = "code_sources"


def upgrade() -> None:
    op.alter_column("repositories", "auth_method", server_default="app", schema=S)
    op.execute(
        """
        UPDATE "code_sources".repositories
        SET status = 'access_revoked', updated_at = now()
        WHERE auth_method IN ('pat', 'public') AND status = 'connected'
        """
    )


def downgrade() -> None:
    # Revoked connections are not restored: the token option no longer exists in the code.
    op.alter_column("repositories", "auth_method", server_default="public", schema=S)
