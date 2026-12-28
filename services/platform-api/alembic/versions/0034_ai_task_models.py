"""ai_providers: one model per task with a fallback; execution log; offline engine removed

- Routes are kept per task (five of them) instead of per small AI step, with a fallback model,
  temperature, output limit, timeout and retries. A task keeps its model only when every step it
  covers already used that same external model; otherwise it starts unset, so no step is sent to
  a model nobody approved for it.
- The offline rules engine (provider kind 'local_heuristic') is deleted. Past usage and agent
  runs keep its name as history.
- Usage records become the execution log: step, agent, provider, attempt, fallback, and an
  execution id joining the attempts of one request. An unknown price is NULL, not zero.

Revision ID: 0034
Revises: 0033
Create Date: 2026-12-26 12:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0034"
down_revision: str | None = "0033"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

S = "ai_providers"
SYSTEM = "00000000-0000-0000-0000-000000000000"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
# New task -> the steps (previously tasks of their own) it covers.
TASK_STEPS = {
    "requirement_analysis": (
        "requirement_analysis",
        "document_extraction",
        "answer_assist",
        "answer_synthesis",
    ),
    "requirement_engineering": ("requirement_generation",),
    "quality_checking": ("quality_check", "answer_check"),
}
OLD_TASKS = tuple(step for steps in TASK_STEPS.values() for step in steps)


def _run(sql: str, **params: object) -> None:
    op.get_bind().execute(sa.text(sql), params)


def _check(table: str, name: str, condition: str) -> None:
    op.drop_constraint(op.f(f"ck_{table}_{name}"), table, schema=S, type_="check")
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, condition, schema=S)


def _merge_routes() -> None:
    conn = op.get_bind()
    chosen: dict[str, object] = {}
    for task, steps in TASK_STEPS.items():
        rows = conn.execute(
            sa.text(
                """
                SELECT r.task, r.model_pk FROM ai_providers.task_routes r
                JOIN ai_providers.models m ON m.id = r.model_pk
                JOIN ai_providers.providers p ON p.id = m.provider_id
                WHERE r.is_enabled AND p.kind <> 'local_heuristic' AND r.task = ANY(:steps)
                """
            ),
            {"steps": list(steps)},
        ).all()
        if len(rows) == len(steps) and len({r.model_pk for r in rows}) == 1:
            chosen[task] = rows[0].model_pk
    conn.execute(sa.text("DELETE FROM ai_providers.task_routes"))
    for task, model_pk in chosen.items():
        _run(
            "INSERT INTO ai_providers.task_routes (task, model_pk, created_by, updated_by) "
            "VALUES (CAST(:t AS varchar), :m, CAST(:s AS uuid), CAST(:s AS uuid))",
            t=task,
            m=model_pk,
            s=SYSTEM,
        )


def upgrade() -> None:
    # Usage: the old task names become steps of the new tasks.
    op.add_column("usage", sa.Column("step", sa.String(length=40), nullable=True), schema=S)
    op.add_column("usage", sa.Column("agent_key", sa.String(length=40), nullable=True), schema=S)
    op.add_column("usage", sa.Column("provider_id", sa.UUID(), nullable=True), schema=S)
    op.add_column(
        "usage", sa.Column("provider_name", sa.String(length=100), nullable=True), schema=S
    )
    op.add_column(
        "usage",
        sa.Column("execution_id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        schema=S,
    )
    op.add_column(
        "usage", sa.Column("attempt", sa.Integer(), server_default="1", nullable=False), schema=S
    )
    op.add_column(
        "usage",
        sa.Column("is_fallback", sa.Boolean(), server_default="false", nullable=False),
        schema=S,
    )
    _run("UPDATE ai_providers.usage SET step = task")
    for task, steps in TASK_STEPS.items():
        _run(
            "UPDATE ai_providers.usage SET task = :t WHERE step = ANY(:steps)",
            t=task,
            steps=list(steps),
        )
    _run(
        """
        UPDATE ai_providers.usage u SET provider_id = p.id, provider_name = p.name
        FROM ai_providers.models m JOIN ai_providers.providers p ON p.id = m.provider_id
        WHERE m.model_id = u.model_id AND p.kind = u.provider_kind
        """
    )
    _run("UPDATE ai_providers.usage SET provider_name = provider_kind WHERE provider_name IS NULL")
    op.alter_column("usage", "step", nullable=False, schema=S)
    op.alter_column("usage", "provider_name", nullable=False, schema=S)
    op.create_index(op.f("ix_ai_providers_usage_created_at"), "usage", ["created_at"], schema=S)
    op.create_index(op.f("ix_ai_providers_usage_execution_id"), "usage", ["execution_id"], schema=S)

    # Prices: zero meant "nobody entered one".
    for column in ("input_cost_per_mtok", "output_cost_per_mtok"):
        op.alter_column("models", column, nullable=True, server_default=None, schema=S)
    _run(
        "UPDATE ai_providers.models SET input_cost_per_mtok = NULL, output_cost_per_mtok = NULL "
        "WHERE input_cost_per_mtok = 0 AND output_cost_per_mtok = 0"
    )
    op.alter_column("usage", "cost_usd", nullable=True, server_default=None, schema=S)
    op.alter_column("runs", "cost_usd", nullable=True, server_default=None, schema="agents")
    for table in ("ai_providers.usage", "agents.runs"):
        _run(
            f"UPDATE {table} SET cost_usd = NULL "  # noqa: S608 - fixed table names
            "WHERE cost_usd = 0 AND input_tokens + output_tokens > 0"
        )

    # Models: what they can do.
    op.add_column("models", sa.Column("max_input_tokens", sa.Integer(), nullable=True), schema=S)
    op.add_column(
        "models",
        sa.Column(
            "capabilities",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default='["structured_output"]',
            nullable=False,
        ),
        schema=S,
    )
    _run(
        """
        UPDATE ai_providers.models m SET capabilities = '["structured_output", "temperature"]'
        FROM ai_providers.providers p
        WHERE p.id = m.provider_id AND p.kind = 'openai_compatible'
        """
    )

    # Providers: the last connection test.
    op.add_column(
        "providers", sa.Column("tested_at", sa.DateTime(timezone=True), nullable=True), schema=S
    )
    op.add_column("providers", sa.Column("test_ok", sa.Boolean(), nullable=True), schema=S)
    op.add_column("providers", sa.Column("test_message", sa.Text(), nullable=True), schema=S)

    # Task settings.
    _merge_routes()
    op.alter_column("task_routes", "model_pk", nullable=True, schema=S)
    op.add_column(
        "task_routes",
        sa.Column(
            "fallback_model_pk",
            sa.UUID(),
            sa.ForeignKey(
                f"{S}.models.id",
                ondelete="RESTRICT",
                name=op.f("fk_task_routes_fallback_model_pk_models"),
            ),
            nullable=True,
        ),
        schema=S,
    )
    op.add_column("task_routes", sa.Column("temperature", sa.Numeric(3, 2)), schema=S)
    op.add_column("task_routes", sa.Column("max_output_tokens", sa.Integer()), schema=S)
    op.add_column(
        "task_routes",
        sa.Column("timeout_seconds", sa.Integer(), server_default="60", nullable=False),
        schema=S,
    )
    op.add_column(
        "task_routes",
        sa.Column("retry_count", sa.Integer(), server_default="1", nullable=False),
        schema=S,
    )

    # The offline engine goes; approvals asked for the old tasks no longer mean anything.
    _run("DELETE FROM ai_providers.providers WHERE kind = 'local_heuristic'")
    _run(
        "UPDATE ai_providers.change_requests SET status = 'cancelled', decided_at = now(), "
        "decision_note = 'AI tasks were regrouped; ask again' "
        "WHERE status = 'pending' AND action = 'route_task'"
    )
    _check(
        "change_requests",
        "action",
        "action IN ('enable_provider', 'route_task', 'set_fallback', 'enable_fallback')",
    )
    _check("providers", "kind", "kind IN ('anthropic', 'openai', 'gemini', 'openai_compatible')")
    # Gemini has its own type with a fixed address: the same host the gateway address named.
    _run(
        "UPDATE ai_providers.providers SET kind = 'gemini', base_url = NULL "
        "WHERE kind = 'openai_compatible' AND rtrim(base_url, '/') = :url",
        url=GEMINI_URL,
    )


def downgrade() -> None:
    conn = op.get_bind()
    _run(
        "UPDATE ai_providers.providers SET kind = 'openai_compatible', base_url = :url "
        "WHERE kind = 'gemini'",
        url=GEMINI_URL,
    )
    _run(
        "UPDATE ai_providers.providers SET kind = 'openai_compatible', "
        "base_url = 'https://api.openai.com/v1' WHERE kind = 'openai'"
    )
    _check("providers", "kind", "kind IN ('local_heuristic', 'anthropic', 'openai_compatible')")
    _run("DELETE FROM ai_providers.change_requests WHERE action = 'set_fallback'")
    _check(
        "change_requests",
        "action",
        "action IN ('enable_provider', 'route_task', 'enable_fallback')",
    )

    # The offline engine comes back, and handles every step whose task has no model.
    provider_id = conn.execute(
        sa.text(
            "INSERT INTO ai_providers.providers (name, kind, data_residency, max_classification, "
            "is_enabled, notes, created_by, updated_by) VALUES ('Local heuristic (offline)', "
            "'local_heuristic', 'In-platform (no data leaves the deployment)', 'restricted', "
            "true, 'Deterministic rules; default for all tasks.', CAST(:s AS uuid), "
            "CAST(:s AS uuid)) RETURNING id"
        ),
        {"s": SYSTEM},
    ).scalar_one()
    local = conn.execute(
        sa.text(
            "INSERT INTO ai_providers.models (provider_id, model_id, display_name, created_by, "
            "updated_by) VALUES (:p, 'heuristic-v1', 'Heuristic v1', CAST(:s AS uuid), "
            "CAST(:s AS uuid)) RETURNING id"
        ),
        {"p": provider_id, "s": SYSTEM},
    ).scalar_one()
    rows = conn.execute(
        sa.text(
            "SELECT task, model_pk FROM ai_providers.task_routes "
            "WHERE is_enabled AND model_pk IS NOT NULL"
        )
    )
    routes = {r.task: r.model_pk for r in rows}
    _run("DELETE FROM ai_providers.task_routes")
    for column in (
        "retry_count",
        "timeout_seconds",
        "max_output_tokens",
        "temperature",
        "fallback_model_pk",
    ):
        op.drop_column("task_routes", column, schema=S)
    op.alter_column("task_routes", "model_pk", nullable=False, schema=S)
    for task, steps in TASK_STEPS.items():
        for step in steps:
            _run(
                "INSERT INTO ai_providers.task_routes (task, model_pk, created_by, updated_by) "
                "VALUES (CAST(:t AS varchar), :m, CAST(:s AS uuid), CAST(:s AS uuid))",
                t=step,
                m=routes.get(task, local),
                s=SYSTEM,
            )

    for column in ("test_message", "test_ok", "tested_at"):
        op.drop_column("providers", column, schema=S)
    for column in ("capabilities", "max_input_tokens"):
        op.drop_column("models", column, schema=S)

    for schema, table in ((S, "usage"), ("agents", "runs")):
        _run(
            f"UPDATE {schema}.{table} SET cost_usd = 0 "  # noqa: S608 - fixed table names
            "WHERE cost_usd IS NULL"
        )
        op.alter_column(table, "cost_usd", nullable=False, server_default="0", schema=schema)
    for column in ("input_cost_per_mtok", "output_cost_per_mtok"):
        _run(
            f"UPDATE ai_providers.models SET {column} = 0 "  # noqa: S608 - fixed column names
            f"WHERE {column} IS NULL"
        )
        op.alter_column("models", column, nullable=False, server_default="0", schema=S)

    _run("UPDATE ai_providers.usage SET task = step")
    op.drop_index(op.f("ix_ai_providers_usage_execution_id"), table_name="usage", schema=S)
    op.drop_index(op.f("ix_ai_providers_usage_created_at"), table_name="usage", schema=S)
    for column in (
        "is_fallback",
        "attempt",
        "execution_id",
        "provider_name",
        "provider_id",
        "agent_key",
        "step",
    ):
        op.drop_column("usage", column, schema=S)
