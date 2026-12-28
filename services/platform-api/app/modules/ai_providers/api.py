from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Response, status
from sqlalchemy import func, select

from app.modules.ai_providers import admin
from app.modules.ai_providers.adapters import target_url
from app.modules.ai_providers.models import (
    AIModel,
    Budget,
    ChangeRequest,
    Provider,
    TaskRoute,
    UsageRecord,
)
from app.modules.ai_providers.schemas import (
    BudgetIn,
    ChangeRequestOut,
    DecisionNoteIn,
    ModelIn,
    ModelOut,
    ModelUpdate,
    ProviderIn,
    ProviderOut,
    ProviderUpdate,
    TaskIn,
    TaskOut,
    TaskSaved,
    UsageRow,
    UsageSummary,
)
from app.modules.ai_providers.service import month_tokens
from app.modules.ai_providers.tasks import TASKS, TaskDefinition
from app.modules.identity import contracts as identity
from app.modules.identity.contracts import CurrentActor, Permission
from app.shared import secrets
from app.shared.db.session import DbSession

router = APIRouter(prefix="/admin/ai", tags=["ai-providers"])


def _provider_out(p: Provider) -> ProviderOut:
    out = ProviderOut.model_validate(p)
    out.secret_configured = secrets.is_configured(p.secret_ref)
    url = target_url(p.kind, p.base_url)
    out.target_host = secrets.host_of(url)
    out.allowed_hosts = secrets.allowed_hosts(p.secret_ref)
    out.host_allowed = secrets.may_send(p.secret_ref, url)
    return out


def _request_out(session: DbSession, cr: ChangeRequest) -> ChangeRequestOut:
    names = identity.get_users(session, [i for i in (cr.created_by, cr.decided_by) if i])
    out = ChangeRequestOut.model_validate(cr)
    out.requested_by_name = names[cr.created_by].display_name if cr.created_by in names else None
    if cr.decided_by and cr.decided_by in names:
        out.decided_by_name = names[cr.decided_by].display_name
    return out


def _pending(response: Response, session: DbSession, cr: ChangeRequest) -> ChangeRequestOut:
    """The change waits for a second administrator: 202 Accepted with the request."""
    response.status_code = status.HTTP_202_ACCEPTED
    return _request_out(session, cr)


@router.get("/providers")
def list_providers(actor: CurrentActor, session: DbSession) -> list[ProviderOut]:
    identity.require(session, actor, Permission.AI_CONFIGURE)
    return [_provider_out(p) for p in session.scalars(select(Provider).order_by(Provider.name))]


@router.post("/providers", status_code=status.HTTP_201_CREATED)
def create_provider(data: ProviderIn, actor: CurrentActor, session: DbSession) -> ProviderOut:
    """Providers are always created switched off."""
    provider, _ = admin.create_provider(session, actor, data)
    return _provider_out(provider)


@router.patch("/providers/{provider_id}")
def update_provider(
    provider_id: UUID,
    data: ProviderUpdate,
    actor: CurrentActor,
    session: DbSession,
    response: Response,
) -> ProviderOut | ChangeRequestOut:
    provider, request = admin.update_provider(session, actor, provider_id, data)
    return _pending(response, session, request) if request else _provider_out(provider)


@router.post("/providers/{provider_id}/test")
def test_provider(provider_id: UUID, actor: CurrentActor, session: DbSession) -> ProviderOut:
    """Checks the address and key without sending any content. A failed test is a result, not an
    error: see test_ok and test_message."""
    return _provider_out(admin.test_provider(session, actor, provider_id))


@router.get("/models")
def list_models(actor: CurrentActor, session: DbSession) -> list[ModelOut]:
    identity.require(session, actor, Permission.AI_CONFIGURE)
    return [
        ModelOut.model_validate(m)
        for m in session.scalars(select(AIModel).order_by(AIModel.display_name))
    ]


@router.post("/models", status_code=status.HTTP_201_CREATED)
def create_model(data: ModelIn, actor: CurrentActor, session: DbSession) -> ModelOut:
    """A requested refusal fallback is created off and sent for approval."""
    model, _ = admin.create_model(session, actor, data)
    return ModelOut.model_validate(model)


@router.patch("/models/{model_pk}")
def update_model(
    model_pk: UUID, data: ModelUpdate, actor: CurrentActor, session: DbSession, response: Response
) -> ModelOut | ChangeRequestOut:
    model, request = admin.update_model(session, actor, model_pk, data)
    return _pending(response, session, request) if request else ModelOut.model_validate(model)


@router.delete("/providers/{provider_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_provider(provider_id: UUID, actor: CurrentActor, session: DbSession) -> None:
    """Deletes a provider and its models. Refused while a task uses any of its models."""
    admin.delete_provider(session, actor, provider_id)


@router.delete("/models/{model_pk}", status_code=status.HTTP_204_NO_CONTENT)
def delete_model(model_pk: UUID, actor: CurrentActor, session: DbSession) -> None:
    """Deletes a model. Refused while a task uses it."""
    admin.delete_model(session, actor, model_pk)


def _task_out(task: TaskDefinition, route: TaskRoute | None) -> TaskOut:
    return TaskOut(
        key=task.key,
        name=task.name,
        description=task.description,
        steps=list(task.steps.values()),
        model_pk=route.model_pk if route else None,
        fallback_model_pk=route.fallback_model_pk if route else None,
        temperature=route.temperature if route else None,
        max_output_tokens=route.max_output_tokens if route else None,
        timeout_seconds=route.timeout_seconds if route else 60,
        retry_count=route.retry_count if route else 1,
        is_active=route.is_enabled if route else True,
    )


@router.get("/tasks")
def list_tasks(actor: CurrentActor, session: DbSession) -> list[TaskOut]:
    """Every AI task, with the model and limits it runs with."""
    identity.require(session, actor, Permission.AI_CONFIGURE)
    routes = {r.task: r for r in session.scalars(select(TaskRoute))}
    return [_task_out(t, routes.get(t.key)) for t in TASKS.values()]


@router.put("/tasks/{key}")
def set_task(
    key: str, data: TaskIn, actor: CurrentActor, session: DbSession, response: Response
) -> TaskSaved:
    """Saves a task's settings. A new model or fallback model waits for a second administrator:
    then the answer is 202 and lists the open requests."""
    requests = admin.set_task(session, actor, key, data)
    if requests:
        response.status_code = status.HTTP_202_ACCEPTED
    route = session.scalar(select(TaskRoute).where(TaskRoute.task == key))
    return TaskSaved(
        task=_task_out(TASKS[key], route),
        pending=[_request_out(session, cr) for cr in requests],
    )


@router.get("/changes")
def list_changes(actor: CurrentActor, session: DbSession) -> list[ChangeRequestOut]:
    """Pending four-eyes requests first, then the most recent decisions."""
    return [_request_out(session, cr) for cr in admin.list_requests(session, actor)]


@router.post("/changes/{request_id}/approve")
def approve_change(
    request_id: UUID, data: DecisionNoteIn, actor: CurrentActor, session: DbSession
) -> ChangeRequestOut:
    return _request_out(session, admin.approve(session, actor, request_id, data.note))


@router.post("/changes/{request_id}/reject")
def reject_change(
    request_id: UUID, data: DecisionNoteIn, actor: CurrentActor, session: DbSession
) -> ChangeRequestOut:
    return _request_out(session, admin.reject(session, actor, request_id, data.note))


@router.post("/changes/{request_id}/cancel")
def cancel_change(request_id: UUID, actor: CurrentActor, session: DbSession) -> ChangeRequestOut:
    return _request_out(session, admin.cancel(session, actor, request_id))


@router.put("/budgets")
def set_budget(data: BudgetIn, actor: CurrentActor, session: DbSession) -> dict[str, object]:
    b = admin.set_budget(session, actor, data)
    return {"project_id": b.project_id, "monthly_token_limit": b.monthly_token_limit}


@router.get("/usage")
def usage(actor: CurrentActor, session: DbSession, project_id: UUID | None = None) -> UsageSummary:
    """This month's executions, from the execution log."""
    identity.require(session, actor, Permission.AI_CONFIGURE)
    start = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    where = [UsageRecord.created_at >= start]
    if project_id:
        where.append(UsageRecord.project_id == project_id)
    ok = UsageRecord.status == "ok"
    tokens = UsageRecord.input_tokens + UsageRecord.output_tokens
    group = (
        UsageRecord.task,
        UsageRecord.step,
        UsageRecord.provider_name,
        UsageRecord.provider_kind,
        UsageRecord.model_id,
    )
    rows = session.execute(
        select(
            *group,
            func.count().label("calls"),
            func.count().filter(ok).label("succeeded"),
            func.count().filter(~ok).label("failed"),
            func.count().filter(UsageRecord.is_fallback).label("fallback_calls"),
            func.sum(UsageRecord.input_tokens).label("input_tokens"),
            func.sum(UsageRecord.output_tokens).label("output_tokens"),
            func.coalesce(func.sum(UsageRecord.cost_usd), 0).label("cost_usd"),
            func.count().filter(UsageRecord.cost_usd.is_(None), tokens > 0).label("unpriced_calls"),
            func.round(func.avg(UsageRecord.latency_ms).filter(ok)).label("avg_latency_ms"),
        )
        .where(*where)
        .group_by(*group)
        .order_by(*group)
    ).all()
    per_execution = (
        select(
            func.bool_or(ok).label("ok"),
            func.bool_or(UsageRecord.is_fallback).label("fallback"),
            func.sum(UsageRecord.latency_ms).label("duration"),
        )
        .where(*where)
        .group_by(UsageRecord.execution_id)
        .subquery()
    )
    done = per_execution.c
    total, succeeded, used_fallback, duration = session.execute(
        select(
            func.count(),
            func.count().filter(done.ok),
            func.count().filter(done.fallback),
            func.round(func.avg(done.duration).filter(done.ok)),
        )
    ).one()
    budget = session.scalar(
        select(Budget).where(
            Budget.project_id.is_(None) if project_id is None else Budget.project_id == project_id
        )
    )
    return UsageSummary(
        month_tokens=month_tokens(session, project_id),
        monthly_token_limit=budget.monthly_token_limit if budget else None,
        executions=total,
        succeeded=succeeded,
        failed=total - succeeded,
        used_fallback=used_fallback,
        avg_duration_ms=duration,
        rows=[UsageRow.model_validate(dict(r._mapping)) for r in rows],
    )
