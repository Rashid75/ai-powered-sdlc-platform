"""integrations: remove the Jira module

Jira will not be used. Its tables (connections, external links, sync jobs) and their schema go;
a future delivery tool brings its own. Downgrading recreates them empty.

Revision ID: 0025
Revises: 0024
Create Date: 2026-12-20 18:00:00
"""

from collections.abc import Sequence
from types import ModuleType

from alembic import op

revision: str = "0025"
down_revision: str | None = "0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _created_by() -> ModuleType:
    """Migration 0015, which created these tables and knows how to drop them."""
    script = op.get_context().script
    if script is None:  # pragma: no cover - always set when Alembic runs migrations
        raise RuntimeError("Run this migration through Alembic")
    return script.get_revision("0015").module


def upgrade() -> None:
    _created_by().downgrade()


def downgrade() -> None:
    _created_by().upgrade()
