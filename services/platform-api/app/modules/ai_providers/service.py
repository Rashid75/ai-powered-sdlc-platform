"""The model router: every AI call in the platform goes through ``execute``.

It finds the task's settings, then for the main model and, if that fails for a temporary reason,
once for the fallback model:

1. checks the provider and model are on, the project's data classification is approved for that
   provider, the input fits and the monthly token budget is not used up;
2. reads the key (only for a host the deployment allows);
3. calls the provider's adapter and validates the answer against the caller's output model.

Every attempt is recorded, in a transaction of its own, so a failure stays in the log when the
request that caused it is rolled back.
"""

import time
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError, BusinessRuleError, NotFoundError, ValidationFailedError
from app.modules.ai_providers.adapters import (
    RECOVERABLE,
    RETRYABLE,
    CallSpec,
    ProviderError,
    bad_output,
    call_model,
    target_url,
)
from app.modules.ai_providers.models import AIModel, Budget, Provider, TaskRoute, UsageRecord
from app.modules.ai_providers.tasks import TASKS
from app.shared import secrets
from app.shared.actor import Actor

RANK = {"internal": 0, "confidential": 1, "restricted": 2}
# Waiting longer than this for one retry is not worth it: use the fallback or fail.
MAX_RETRY_WAIT_SECONDS = 10.0
# Rough size of one token, for checking a model's input limit before sending.
CHARS_PER_TOKEN = 4


@dataclass
class GenerationResult:
    output: dict[str, Any]
    provider_kind: str
    provider_name: str
    model_id: str
    input_tokens: int
    output_tokens: int
    # None: the model has no price, so the cost is unknown.
    cost_usd: Decimal | None
    latency_ms: int
    fallback_used: bool


@dataclass(frozen=True)
class _Target:
    provider: Provider
    model: AIModel
    is_fallback: bool


class _BlockedError(Exception):
    """A check failed before anything was sent."""

    def __init__(self, code: str, error: AppError) -> None:
        super().__init__(code)
        self.code, self.error = code, error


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


def cost_of(model: AIModel, inp: int, out: int) -> Decimal | None:
    if inp == 0 and out == 0:
        return Decimal(0)
    if model.input_cost_per_mtok is None or model.output_cost_per_mtok is None:
        return None
    cost = Decimal(inp) * model.input_cost_per_mtok + Decimal(out) * model.output_cost_per_mtok
    return (cost / Decimal(1_000_000)).quantize(Decimal("0.000001"))


class _Execution:
    """One request to the router: its settings, its deadline and its log."""

    def __init__(
        self,
        session: Session,
        settings: Settings,
        route: TaskRoute,
        *,
        classification: str,
        system: str,
        prompt: str,
        output_model: type[BaseModel],
        log: dict[str, Any],
    ) -> None:
        self.session, self.settings, self.route = session, settings, route
        self.classification, self.system, self.prompt = classification, system, prompt
        self.output_model, self.schema = output_model, output_model.model_json_schema()
        self.log = {**log, "execution_id": uuid4()}
        self.deadline = time.monotonic() + settings.ai_total_timeout_seconds
        self.attempt = 0

    def target(self, model_pk: UUID, *, is_fallback: bool) -> _Target:
        model = get_model(self.session, model_pk)
        return _Target(get_provider(self.session, model.provider_id), model, is_fallback)

    def record(self, target: _Target, status: str, **values: Any) -> None:
        bind = self.session.get_bind()
        with Session(bind=bind, join_transaction_mode="create_savepoint") as log:
            log.add(
                UsageRecord(
                    **self.log,
                    attempt=self.attempt,
                    is_fallback=target.is_fallback,
                    provider_id=target.provider.id,
                    provider_name=target.provider.name,
                    provider_kind=target.provider.kind,
                    model_id=target.model.model_id,
                    status=status,
                    **values,
                )
            )
            log.commit()

    def check(self, target: _Target) -> str:
        """Everything that must hold before content is sent. Returns the key."""
        provider, model = target.provider, target.model
        if not provider.is_enabled or not model.is_enabled:
            raise _BlockedError(
                "provider_disabled",
                BusinessRuleError(
                    f"{provider.name} / {model.display_name} is switched off. An administrator "
                    "can switch it on or choose another model in AI providers."
                ),
            )
        if RANK[self.classification] > RANK[provider.max_classification]:
            raise _BlockedError(
                "classification",
                BusinessRuleError(
                    f"{provider.name} is approved only up to '{provider.max_classification}' "
                    f"data; this project is '{self.classification}'. Choose an approved "
                    "provider for this task."
                ),
            )
        size = len(self.system) + len(self.prompt)
        limit = model.max_input_tokens
        if size > self.settings.ai_max_input_chars or (limit and size / CHARS_PER_TOKEN > limit):
            raise _BlockedError(
                "input_too_large",
                ValidationFailedError(
                    "The input is larger than the AI input limit; split the document or "
                    "requirement instead of sending it truncated."
                ),
            )
        try:
            _check_budget(self.session, self.log["project_id"])
        except BusinessRuleError as exc:
            raise _BlockedError("budget", exc) from exc
        try:
            return secrets.resolve_for(
                provider.secret_ref, target_url(provider.kind, provider.base_url)
            )
        except BusinessRuleError as exc:
            raise _BlockedError("credential", exc) from exc

    def call_once(self, target: _Target, api_key: str) -> GenerationResult:
        provider, model, route = target.provider, target.model, self.route
        self.attempt += 1
        takes_temperature = "temperature" in model.capabilities
        spec = CallSpec(
            kind=provider.kind,
            model_id=model.model_id,
            base_url=provider.base_url,
            api_key=api_key,
            effort=model.effort,
            max_output_tokens=min(
                model.max_output_tokens, route.max_output_tokens or model.max_output_tokens
            ),
            inference_geo=provider.inference_geo,
            allow_refusal_fallback=model.allow_refusal_fallback,
            timeout_seconds=max(
                1.0,
                min(
                    route.timeout_seconds,
                    self.settings.ai_request_timeout_seconds,
                    self.deadline - time.monotonic(),
                ),
            ),
            temperature=float(route.temperature)
            if takes_temperature and route.temperature is not None
            else None,
        )
        started = time.monotonic()

        def elapsed() -> int:
            return int((time.monotonic() - started) * 1000)

        try:
            raw, inp, out = call_model(
                spec, system=self.system, prompt=self.prompt, schema=self.schema
            )
            try:
                output = self.output_model.model_validate(raw).model_dump(mode="json")
            except ValidationError as exc:
                raise bad_output(inp, out) from exc
        except ProviderError as exc:
            self.record(
                target,
                "refused" if exc.reason == "refusal" else "error",
                input_tokens=exc.input_tokens,
                output_tokens=exc.output_tokens,
                cost_usd=cost_of(model, exc.input_tokens, exc.output_tokens),
                latency_ms=elapsed(),
                error_code=exc.reason,
            )
            raise
        result = GenerationResult(
            output=output,
            provider_kind=provider.kind,
            provider_name=provider.name,
            model_id=model.model_id,
            input_tokens=inp,
            output_tokens=out,
            cost_usd=cost_of(model, inp, out),
            latency_ms=elapsed(),
            fallback_used=target.is_fallback,
        )
        self.record(
            target,
            "ok",
            input_tokens=inp,
            output_tokens=out,
            cost_usd=result.cost_usd,
            latency_ms=result.latency_ms,
        )
        return result

    def _wait_before_retry(self, exc: ProviderError, retry: int) -> bool:
        """Waits if another try on the same model makes sense; False when it does not."""
        if exc.reason not in RETRYABLE or retry >= self.route.retry_count:
            return False
        # Time already lost is better spent on the fallback than on a slow provider.
        if exc.reason == "timeout" and self.route.fallback_model_pk:
            return False
        wait = exc.retry_after if exc.retry_after is not None else 0.5 * 2**retry
        if wait > MAX_RETRY_WAIT_SECONDS or time.monotonic() + wait >= self.deadline:
            return False
        time.sleep(wait)
        return True

    def run(self, target: _Target, *, retries: bool) -> GenerationResult:
        try:
            api_key = self.check(target)
        except _BlockedError as blocked:
            self.attempt += 1
            self.record(target, "blocked", cost_usd=Decimal(0), error_code=blocked.code)
            raise
        retry = 0
        while True:
            try:
                return self.call_once(target, api_key)
            except ProviderError as exc:
                if not retries or not self._wait_before_retry(exc, retry):
                    raise
                retry += 1


def execute(
    session: Session,
    settings: Settings,
    actor: Actor,
    *,
    task_key: str,
    step: str,
    project_id: UUID | None,
    classification: str,
    system: str,
    prompt: str,
    output_model: type[BaseModel],
    agent_key: str | None = None,
    agent_run_id: UUID | None = None,
) -> GenerationResult:
    """Run one step of an AI task on the model an administrator chose for the task.

    ``output`` of the result matches ``output_model``. Raises an ``AppError`` people can act on.
    """
    task = TASKS[task_key]
    if step not in task.steps:
        raise ValueError(f"{step} is not a step of {task_key}")
    route = session.scalar(select(TaskRoute).where(TaskRoute.task == task_key))
    if route is None or route.model_pk is None:
        raise BusinessRuleError(
            f"No AI model is set for {task.name}. An administrator can choose one in AI providers."
        )
    if not route.is_enabled:
        raise BusinessRuleError(f"{task.name} is switched off by an administrator")
    execution = _Execution(
        session,
        settings,
        route,
        classification=classification,
        system=system,
        prompt=prompt,
        output_model=output_model,
        log={
            "agent_run_id": agent_run_id,
            "agent_key": agent_key,
            "project_id": project_id,
            "task": task_key,
            "step": step,
            "created_by": actor.id,
        },
    )
    try:
        return execution.run(execution.target(route.model_pk, is_fallback=False), retries=True)
    except _BlockedError as blocked:
        raise blocked.error from blocked
    except ProviderError as exc:
        if exc.reason not in RECOVERABLE:
            raise
        failed = exc
    if route.fallback_model_pk is None:
        raise BusinessRuleError(
            f"{failed.message}, and no fallback model is set for {task.name}. Try again later."
        ) from failed
    if time.monotonic() >= execution.deadline:
        raise BusinessRuleError(f"{failed.message}. Try again later.") from failed
    try:
        return execution.run(
            execution.target(route.fallback_model_pk, is_fallback=True), retries=False
        )
    except _BlockedError as blocked:
        reason = blocked.error.message
    except ProviderError as exc:
        reason = exc.message
    raise BusinessRuleError(
        f"{failed.message}. The fallback model could not be used either: {reason}"
    ) from failed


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
