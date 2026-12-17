"""reviews: separate the review round (Validate) from sign-off (Approve)

`kind` is 'review' (stakeholders check the generated spec, no MFA) or 'signoff' (approval roles
sign with MFA, as before). Existing rows are sign-offs. `checklist` keeps the reviewer's ticked
role checklist items with the decision, for the audit trail.

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-16 15:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "reviews",
        sa.Column("kind", sa.String(length=10), nullable=False, server_default="signoff"),
        schema="workflows",
    )
    op.create_check_constraint(
        op.f("ck_reviews_kind"), "reviews", "kind IN ('review', 'signoff')", schema="workflows"
    )
    op.add_column(
        "reviews",
        sa.Column(
            "checklist",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default="[]",
        ),
        schema="workflows",
    )


def downgrade() -> None:
    op.drop_column("reviews", "checklist", schema="workflows")
    op.drop_constraint(op.f("ck_reviews_kind"), "reviews", schema="workflows", type_="check")
    op.drop_column("reviews", "kind", schema="workflows")
