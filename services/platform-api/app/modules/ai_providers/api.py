from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Response, status
from sqlalchemy import case, func, select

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
    RouteIn,
    RouteOut,
    Task,
    UsageRow,
    UsageSummary,
)
from app.modules.ai_providers.service import month_tokens
from app.modules.identity import contracts as identity
from app.modules.identity.contracts import CurrentActor, Permission
from app.shared import secrets
from app.shared.db.session import DbSession

router = APIRouter(prefix="/admin/ai", tags=["ai-providers"])


def _provider_out(p: Provider) -> ProviderOut:
    out = ProviderOut.model_validate(p)
    local = p.kind == "local_heuristic"
    out.secret_configured = local or secrets.is_configured(p.secret_ref)
    url = target_url(p.kind, p.base_url)
    out.target_host = secrets.host_of(url)
    out.allowed_hosts = secrets.allowed_hosts(p.secret_ref)
    out.host_allowed = local or secrets.may_send(p.secret_ref, url)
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
    """External providers are always created switched off."""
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


@router.get("/models")
def list_models(actor: CurrentActor, session: DbSession) -> list[ModelOut]:
    identity.require(session, actor, Permission.AI_CONFIGURE)
    return [
        ModelOut.model_validate(m)
        for m in session.scalars(select(AIModel).order_by(AIModel.display_name))
    ]


@router.post("/models", status_code=status.HTTP_201_CREATED)
def create_model(data: ModelIn, actor: CurrentActor, session: DbSession) -> ModelOut:
    """A requested fallback on an external model is created off and sent for approval."""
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
    """Deletes a provider and its models. Refused while any of its models handles a task."""
    admin.delete_provider(session, actor, provider_id)


@router.delete("/models/{model_pk}", status_code=status.HTTP_204_NO_CONTENT)
def delete_model(model_pk: UUID, actor: CurrentActor, session: DbSession) -> None:
    """Deletes a model. Refused while a task is routed to it."""
    admin.delete_model(session, actor, model_pk)


@router.get("/routes")
def list_routes(actor: CurrentActor, session: DbSession) -> list[RouteOut]:
    identity.require(session, actor, Permission.AI_CONFIGURE)
    rows = session.execute(
        select(TaskRoute, AIModel, Provider)
        .join(AIModel, AIModel.id == TaskRoute.model_pk)
        .join(Provider, Provider.id == AIModel.provider_id)
        .order_by(TaskRoute.task)
    ).all()
    return [
        RouteOut(
            task=r.task,
            model_pk=m.id,
            model_name=m.display_name,
            provider_name=p.name,
            provider_kind=p.kind,
            max_classification=p.max_classification,
            is_enabled=r.is_enabled,
        )
        for r, m, p in rows
    ]


@router.put("/routes/{task}")
def set_route(
    task: Task, data: RouteIn, actor: CurrentActor, session: DbSession, response: Response
) -> RouteOut | ChangeRequestOut:
    request = admin.set_route(session, actor, task, data.model_pk, data.is_enabled)
    if request:
        return _pending(response, session, request)
    return next(r for r in list_routes(actor, session) if r.task == task)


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
    identity.require(session, actor, Permission.AI_CONFIGURE)
    start = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    stmt = (
        select(
            UsageRecord.task,
            UsageRecord.provider_kind,
            UsageRecord.model_id,
            func.count(),
            func.sum(UsageRecord.input_tokens),
            func.sum(UsageRecord.output_tokens),
            func.sum(UsageRecord.cost_usd),
            func.sum(case((UsageRecord.status != "ok", 1), else_=0)),
        )
        .where(UsageRecord.created_at >= start)
        .group_by(UsageRecord.task, UsageRecord.provider_kind, UsageRecord.model_id)
    )
    if project_id:
        stmt = stmt.where(UsageRecord.project_id == project_id)
    budget = session.scalar(
        select(Budget).where(
            Budget.project_id.is_(None) if project_id is None else Budget.project_id == project_id
        )
    )
    return UsageSummary(
        month_tokens=month_tokens(session, project_id),
        monthly_token_limit=budget.monthly_token_limit if budget else None,
        rows=[
            UsageRow(
                task=t,
                provider_kind=k,
                model_id=m,
                calls=int(c),
                input_tokens=int(i or 0),
                output_tokens=int(o or 0),
                cost_usd=Decimal(cost or 0),
                blocked_or_failed=int(f or 0),
            )
            for t, k, m, c, i, o, cost, f in session.execute(stmt).all()
        ],
    )
