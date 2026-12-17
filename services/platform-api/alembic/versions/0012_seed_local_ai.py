"""ai_providers: seed the offline local-heuristic provider and route every task to it

No external model is configured by default: nothing leaves the platform until an administrator
adds an approved provider (with a data-classification approval) and re-routes a task.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-16
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SYSTEM = "00000000-0000-0000-0000-000000000000"
NAME = "Local heuristic (offline)"
TASKS = (
    "requirement_analysis",
    "stakeholder_analysis",
    "requirement_generation",
    "quality_check",
    "document_extraction",
)


def upgrade() -> None:
    conn = op.get_bind()
    provider_id = conn.execute(
        sa.text(
            """
            INSERT INTO ai_providers.providers
                (name, kind, data_residency, max_classification, is_enabled, notes,
                 created_by, updated_by)
            VALUES (:name, 'local_heuristic', 'In-platform (no data leaves the deployment)',
                    'restricted', true,
                    'Deterministic rules; default for all tasks.',
                    CAST(:s AS uuid), CAST(:s AS uuid))
            ON CONFLICT (name) DO UPDATE SET name = EXCLUDED.name
            RETURNING id
            """
        ),
        {"name": NAME, "s": SYSTEM},
    ).scalar_one()
    model_id = conn.execute(
        sa.text(
            """
            INSERT INTO ai_providers.models
                (provider_id, model_id, display_name, created_by, updated_by)
            VALUES (:p, 'heuristic-v1', 'Heuristic v1', CAST(:s AS uuid), CAST(:s AS uuid))
            ON CONFLICT (provider_id, model_id) DO UPDATE SET model_id = EXCLUDED.model_id
            RETURNING id
            """
        ),
        {"p": provider_id, "s": SYSTEM},
    ).scalar_one()
    for task in TASKS:
        conn.execute(
            sa.text(
                """
                INSERT INTO ai_providers.task_routes (task, model_pk, created_by, updated_by)
                VALUES (CAST(:t AS varchar), :m, CAST(:s AS uuid), CAST(:s AS uuid))
                ON CONFLICT (task) DO NOTHING
                """
            ),
            {"t": task, "m": model_id, "s": SYSTEM},
        )


def downgrade() -> None:
    conn = op.get_bind()
    conn.execute(sa.text("DELETE FROM ai_providers.task_routes"))
    conn.execute(sa.text("DELETE FROM ai_providers.providers WHERE name = :n"), {"n": NAME})
