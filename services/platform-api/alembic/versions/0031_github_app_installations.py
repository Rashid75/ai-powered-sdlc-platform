"""code_sources: how each repository is reached (GitHub App or token) and GitHub App installations
linked to projects

Additive only: no existing row or column is removed. Existing repositories get an auth_method
derived from what they already hold (an installation id means the App; a public repository
without one was read anonymously; anything else used the server's token).

Revision ID: 0031
Revises: 0030
Create Date: 2026-12-22 20:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0031"
down_revision: str | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

S = "code_sources"


def upgrade() -> None:
    op.add_column(
        "repositories",
        sa.Column("auth_method", sa.String(length=10), server_default="public", nullable=False),
        schema=S,
    )
    op.execute(
        """
        UPDATE "code_sources".repositories SET auth_method = CASE
          WHEN installation_id IS NOT NULL THEN 'app'
          WHEN visibility = 'public' THEN 'public'
          ELSE 'pat' END
        """
    )
    op.create_check_constraint(
        op.f("ck_repositories_auth_method"),
        "repositories",
        "auth_method IN ('app', 'pat', 'public')",
        schema=S,
    )
    op.create_table(
        "installations",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column("updated_by", sa.UUID(), nullable=False),
        sa.Column("project_id", sa.UUID(), nullable=False),
        sa.Column("installation_id", sa.BigInteger(), nullable=False),
        sa.Column("account_login", sa.String(length=100), nullable=False),
        sa.Column("account_type", sa.String(length=20), nullable=False),
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("repository_selection", sa.String(length=10), nullable=False),
        sa.Column("status", sa.String(length=10), server_default="active", nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("unlinked_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('active', 'revoked', 'unlinked')", name=op.f("ck_installations_status")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_installations")),
        schema=S,
    )
    op.create_index(
        "ix_code_sources_installations_project_id", "installations", ["project_id"], schema=S
    )
    op.create_index(
        "uq_installations_project_installation",
        "installations",
        ["project_id", "installation_id"],
        unique=True,
        schema=S,
        postgresql_where=sa.text("status = 'active'"),
    )


def downgrade() -> None:
    op.drop_table("installations", schema=S)
    op.drop_constraint(op.f("ck_repositories_auth_method"), "repositories", schema=S, type_="check")
    op.drop_column("repositories", "auth_method", schema=S)
