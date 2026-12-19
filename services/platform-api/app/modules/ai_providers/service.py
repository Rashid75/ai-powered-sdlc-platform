"""The AI gateway: every model call goes through ``generate``.

Order of checks (each failure is recorded as a usage row and refused):
1. route for the task (no route -> local heuristic, never an unapproved model);
2. provider and model enabled;
3. data classification: the project's classification must not exceed the provider's approval;
4. secret configured; input size ceiling; monthly token budget.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import BusinessRuleError, NotFoundError, ValidationFailedError
from app.modules.ai_providers.adapters import CallSpec, ModelRefusedError, call_model, target_url
from app.modules.ai_providers.models import AIModel, Budget, Provider, TaskRoute, UsageRecord
from app.shared import secrets
from app.shared.actor import Actor

RANK = {"internal": 0, "confidential": 1, "restricted": 2}
TASKS = (
    "requirement_analysis",
    "stakeholder_analysis",
    "requirement_generation",
    "quality_check",
    "document_extraction",
    "answer_synthesis",
    "answer_assist",
)


@dataclass
class GenerationResult:
    output: dict[str, Any]
    provider_kind: str
    provider_name: str
    model_id: str
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal
    latency_ms: int


def _route(session: Session, task: str) -> tuple[Provider, AIModel] | None:
    route = session.scalar(select(TaskRoute).where(TaskRoute.task == task))
    if route is None or not route.is_enabled:
        return None
    model = session.get(AIModel, route.model_pk)
    if model is None:
        return None
    provider = session.get(Provider, model.provider_id)
    if provider is None:
        return None
    return provider, model


def month_tokens(session: Session, project_id: UUID | None) -> int:
    start = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    stmt = select(
        func.coalesce(func.sum(UsageRecord.input_tokens + UsageRecord.output_tokens), 0)
    ).where(UsageRecord.created_at >= start)
    if project_id is not None:
        stmt = stmt.where(UsageRecord.project_id == project_id)
    return int(session.scalar(stmt) or 0)


def _check_budget(session: Session, project_id: UUID | None) -> None:
    for scope in (None, project_id) if project_id else (None,):
        budget = session.scalar(
            select(Budget).where(
                Budget.project_id.is_(None) if scope is None else Budget.project_id == scope
            )
        )
        if budget and month_tokens(session, scope) >= budget.monthly_token_limit:
            where = "platform" if scope is None else "project"
            raise BusinessRuleError(f"The monthly AI token budget for this {where} is used up")


def generate(
    session: Session,
    settings: Settings,
    actor: Actor,
    *,
    task: str,
    project_id: UUID | None,
    classification: str,
    system: str,
    prompt: str,
    schema: dict[str, Any],
    heuristic: Callable[[], dict[str, Any]],
    agent_run_id: UUID | None,
) -> GenerationResult:
    routed = _route(session, task)
    if routed is None:
        provider_kind, provider_name, model_id = (
            "local_heuristic",
            "Local heuristic",
            "heuristic-v1",
        )
        spec = None
        model = None
    else:
        provider, model = routed
        provider_kind, provider_name, model_id = provider.kind, provider.name, model.model_id

    def record(
        status: str,
        inp: int = 0,
        out: int = 0,
        cost: Decimal = Decimal(0),
        latency: int = 0,
        error: str | None = None,
    ) -> None:
        session.add(
            UsageRecord(
                agent_run_id=agent_run_id,
                project_id=project_id,
                task=task,
                provider_kind=provider_kind,
                model_id=model_id,
                input_tokens=inp,
                output_tokens=out,
                cost_usd=cost,
                latency_ms=latency,
                status=status,
                error_code=error,
                created_by=actor.id,
            )
        )
        session.flush()

    if routed is not None:
        provider, model = routed
        if not provider.is_enabled or not model.is_enabled:
            record("blocked", error="provider_disabled")
            raise BusinessRuleError(f"The AI provider for {task} is disabled")
        if RANK[classification] > RANK[provider.max_classification]:
            record("blocked", error="classification")
            raise BusinessRuleError(
                f"{provider.name} is approved only up to '{provider.max_classification}' data; "
                f"this project is '{classification}'. Route this task to an approved provider."
            )
        if provider.kind != "local_heuristic":
            if len(system) + len(prompt) > settings.ai_max_input_chars:
                record("blocked", error="input_too_large")
                raise ValidationFailedError(
                    "The input is larger than the AI input limit; split the document or "
                    "requirement instead of sending it truncated."
                )
            _check_budget(session, project_id)
        spec = CallSpec(
            kind=provider.kind,
            model_id=model.model_id,
            base_url=provider.base_url,
            # Only to a host the deployment allows for this key (APP_SECRET_HOSTS_<REF>).
            api_key=secrets.resolve_for(
                provider.secret_ref, target_url(provider.kind, provider.base_url)
            )
            if provider.kind != "local_heuristic"
            else None,
            effort=model.effort,
            max_output_tokens=model.max_output_tokens,
            inference_geo=provider.inference_geo,
            allow_refusal_fallback=model.allow_refusal_fallback,
            timeout_seconds=settings.ai_request_timeout_seconds,
        )

    started = time.monotonic()
    try:
        if spec is None:
            output, inp, out = heuristic(), 0, 0
        else:
            output, inp, out = call_model(
                spec, system=system, prompt=prompt, schema=schema, heuristic=heuristic
            )
    except ModelRefusedError:
        record("refused", latency=int((time.monotonic() - started) * 1000), error="refusal")
        raise
    except BusinessRuleError as exc:
        record("error", latency=int((time.monotonic() - started) * 1000), error=type(exc).__name__)
        raise
    latency = int((time.monotonic() - started) * 1000)
    cost = Decimal(0)
    if model is not None:
        cost = (
            Decimal(inp) * model.input_cost_per_mtok + Decimal(out) * model.output_cost_per_mtok
        ) / Decimal(1_000_000)
    record("ok", inp, out, cost.quantize(Decimal("0.000001")), latency)
    return GenerationResult(
        output=output,
        provider_kind=provider_kind,
        provider_name=provider_name,
        model_id=model_id,
        input_tokens=inp,
        output_tokens=out,
        cost_usd=cost,
        latency_ms=latency,
    )


def get_provider(session: Session, provider_id: UUID) -> Provider:
    p = session.get(Provider, provider_id)
    if p is None:
        raise NotFoundError("Provider not found")
    return p


def get_model(session: Session, model_pk: UUID) -> AIModel:
    m = session.get(AIModel, model_pk)
    if m is None:
        raise NotFoundError("Model not found")
    return m
