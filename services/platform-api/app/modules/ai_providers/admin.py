"""Administration of providers, models, tasks and budgets (permission ai.configure).

Safeguards (each enforced here, whatever the client does):

- every change needs ``ai.configure`` **and** MFA;
- a provider's key is only sent to hosts the deployment allows for it
  (``APP_SECRET_HOSTS_<REF>``, see ``app.shared.secrets``); only gateways have an editable
  address;
- four-eyes: switching on a provider, giving a task a model or a fallback model and letting a
  provider retry declined requests on another of its models are *requested* by one administrator
  and applied only when a different administrator, with MFA, approves;
- changing a provider's address, key or data level switches it off; switching it back on needs
  approval again;
- switching anything off is immediate (the safe direction), but something tasks are using needs
  an explicit confirmation, because those tasks stop working.
"""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.errors import (
    BusinessRuleError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationFailedError,
)
from app.modules.ai_providers.adapters import target_url, test_connection
from app.modules.ai_providers.models import AIModel, Budget, ChangeRequest, Provider, TaskRoute
from app.modules.ai_providers.schemas import (
    BudgetIn,
    ModelIn,
    ModelUpdate,
    ProviderIn,
    ProviderUpdate,
    TaskIn,
)
from app.modules.ai_providers.service import RANK, get_model, get_provider
from app.modules.ai_providers.tasks import TASKS
from app.modules.audit.contracts import diff, record_event
from app.modules.identity import contracts as identity
from app.modules.identity.contracts import Permission
from app.modules.notifications import contracts as notifications
from app.shared import secrets
from app.shared.actor import Actor

# Changing any of these on a provider switches it off until approved again.
GUARDED_FIELDS = ("base_url", "secret_ref", "max_classification")


def _require_admin(session: Session, actor: Actor) -> None:
    identity.require(session, actor, Permission.AI_CONFIGURE)
    if not actor.mfa_verified:
        raise ForbiddenError("Changing AI settings requires multi-factor authentication")


def _guard_classification(level: str, justification: str | None) -> None:
    """Sending confidential or restricted data to a model outside the platform needs a written
    justification (e.g. DPIA reference, residency approval). Always audited."""
    if RANK[level] > RANK["internal"] and not justification:
        raise ValidationFailedError(
            "Approving a provider above 'internal' data needs a justification "
            "(e.g. DPIA / data-residency approval reference)"
        )


def _guard_address(kind: str, base_url: str | None) -> None:
    if kind != "openai_compatible" and base_url:
        raise ValidationFailedError(
            "This provider type always uses its official endpoint; it takes no base_url"
        )
    if kind == "openai_compatible" and not base_url:
        raise ValidationFailedError("OpenAI-compatible providers need a base_url")


def _snapshot(p: Provider) -> dict[str, Any]:
    """The provider settings an approval is given for."""
    return {
        "kind": p.kind,
        "base_url": p.base_url,
        "secret_ref": p.secret_ref,
        "max_classification": p.max_classification,
        "data_residency": p.data_residency,
    }


def ready_to_enable(p: Provider) -> list[str]:
    """Why a provider cannot be switched on yet (empty when it can)."""
    problems = []
    if not secrets.is_configured(p.secret_ref):
        problems.append(f"APP_SECRET_{p.secret_ref} is not set on the server")
    url = target_url(p.kind, p.base_url)
    if not secrets.may_send(p.secret_ref, url):
        problems.append(
            f"the server does not allow APP_SECRET_{p.secret_ref} to be sent to "
            f"{secrets.host_of(url) or 'this address'} (APP_SECRET_HOSTS_{p.secret_ref})"
        )
    return problems


# ---------------------------------------------------------------- change requests


def _open_request(
    session: Session,
    actor: Actor,
    action: str,
    target_id: UUID,
    payload: dict[str, Any],
    summary: str,
) -> ChangeRequest:
    for existing in session.scalars(
        select(ChangeRequest).where(
            ChangeRequest.action == action,
            ChangeRequest.target_id == target_id,
            ChangeRequest.status == "pending",
        )
    ):
        if existing.payload.get("task") == payload.get("task"):
            return existing
    cr = ChangeRequest(
        action=action,
        target_id=target_id,
        payload=payload,
        summary=summary,
        status="pending",
        created_by=actor.id,
        updated_by=actor.id,
    )
    session.add(cr)
    session.flush()
    record_event(
        session,
        actor,
        action="ai_change.requested",
        entity_type="ai_change_request",
        entity_id=cr.id,
        summary=f"Requested: {summary}",
        changes={"action": action, "payload": payload},
    )
    notifications.notify(
        session,
        actor,
        [a for a in identity.administrator_ids(session) if a != actor.id],
        kind="ai.change_requested",
        title=f"AI setting change needs a second administrator: {summary}",
        link="/admin/ai",
        entity_type="ai_change_request",
        entity_id=cr.id,
    )
    return cr


def _cancel_pending(session: Session, actor: Actor, target_id: UUID, reason: str) -> None:
    for cr in session.scalars(
        select(ChangeRequest).where(
            ChangeRequest.target_id == target_id, ChangeRequest.status == "pending"
        )
    ):
        _close(session, actor, cr, "cancelled", reason)


def _close(
    session: Session, actor: Actor, cr: ChangeRequest, status: str, note: str | None
) -> None:
    cr.status, cr.decided_by, cr.decided_at = status, actor.id, datetime.now(UTC)
    cr.decision_note, cr.updated_by = note, actor.id
    session.flush()
    record_event(
        session,
        actor,
        action=f"ai_change.{status}",
        entity_type="ai_change_request",
        entity_id=cr.id,
        summary=f"{status.capitalize()}: {cr.summary}",
        changes={"note": note},
    )


def get_request(session: Session, request_id: UUID) -> ChangeRequest:
    cr = session.get(ChangeRequest, request_id)
    if cr is None:
        raise NotFoundError("Change request not found")
    return cr


def list_requests(session: Session, actor: Actor) -> list[ChangeRequest]:
    identity.require(session, actor, Permission.AI_CONFIGURE)
    rows = session.scalars(
        select(ChangeRequest).order_by(ChangeRequest.created_at.desc()).limit(50)
    ).all()
    return sorted(rows, key=lambda r: r.status != "pending")


def approve(session: Session, actor: Actor, request_id: UUID, note: str | None) -> ChangeRequest:
    _require_admin(session, actor)
    cr = get_request(session, request_id)
    if cr.status != "pending":
        raise BusinessRuleError("This request was already decided")
    if cr.created_by == actor.id:
        raise ForbiddenError("A second administrator must approve this change (four-eyes)")
    if cr.action == "enable_provider":
        p = get_provider(session, cr.target_id)
        if _snapshot(p) != cr.payload.get("snapshot"):
            _close(session, actor, cr, "cancelled", "Provider settings changed after the request")
            return cr
        problems = ready_to_enable(p)
        if problems:
            raise BusinessRuleError("Cannot switch it on yet: " + "; ".join(problems))
        _guard_classification(p.max_classification, p.classification_justification)
        p.is_enabled, p.updated_by = True, actor.id
    elif cr.action in ("route_task", "set_fallback"):
        m = get_model(session, cr.target_id)
        p = get_provider(session, m.provider_id)
        if _snapshot(p) != cr.payload.get("snapshot"):
            _close(session, actor, cr, "cancelled", "Provider settings changed after the request")
            return cr
        if not p.is_enabled or not m.is_enabled:
            raise BusinessRuleError("Switch on the provider and model before using them")
        _apply_model(session, actor, str(cr.payload["task"]), cr.action, m, p)
    elif cr.action == "enable_fallback":
        m = get_model(session, cr.target_id)
        m.allow_refusal_fallback, m.updated_by = True, actor.id
    _close(session, actor, cr, "approved", note)
    notifications.notify(
        session,
        actor,
        [cr.created_by],
        kind="ai.change_approved",
        title=f"Approved: {cr.summary}",
        link="/admin/ai",
        entity_type="ai_change_request",
        entity_id=cr.id,
    )
    return cr


def reject(session: Session, actor: Actor, request_id: UUID, note: str | None) -> ChangeRequest:
    _require_admin(session, actor)
    cr = get_request(session, request_id)
    if cr.status != "pending":
        raise BusinessRuleError("This request was already decided")
    if cr.created_by == actor.id:
        raise ForbiddenError("Cancel your own request instead of rejecting it")
    if not note:
        raise ValidationFailedError("Say why the change is rejected")
    _close(session, actor, cr, "rejected", note)
    return cr


def cancel(session: Session, actor: Actor, request_id: UUID) -> ChangeRequest:
    _require_admin(session, actor)
    cr = get_request(session, request_id)
    if cr.status != "pending":
        raise BusinessRuleError("This request was already decided")
    if cr.created_by != actor.id:
        raise ForbiddenError("Only the person who asked can cancel; reject it instead")
    _close(session, actor, cr, "cancelled", "Cancelled by the requester")
    return cr


# ---------------------------------------------------------------- providers


def create_provider(
    session: Session, actor: Actor, data: ProviderIn
) -> tuple[Provider, ChangeRequest | None]:
    _require_admin(session, actor)
    _guard_classification(data.max_classification, data.classification_justification)
    _guard_address(data.kind, data.base_url)
    if not data.secret_ref:
        raise ValidationFailedError("Providers need a secret_ref")
    # Providers always start switched off; switching on is a separate, approved step.
    p = Provider(
        **{**data.model_dump(), "is_enabled": False}, created_by=actor.id, updated_by=actor.id
    )
    session.add(p)
    session.flush()
    record_event(
        session,
        actor,
        action="ai_provider.created",
        entity_type="ai_provider",
        entity_id=p.id,
        summary=f"AI provider {p.name} ({p.kind}) added",
        changes={
            "max_classification": p.max_classification,
            "data_residency": p.data_residency,
            "target_host": secrets.host_of(target_url(p.kind, p.base_url)),
            "is_enabled": p.is_enabled,
        },
    )
    request = _request_enable(session, actor, p) if data.is_enabled else None
    return p, request


def _request_enable(session: Session, actor: Actor, p: Provider) -> ChangeRequest:
    return _open_request(
        session,
        actor,
        "enable_provider",
        p.id,
        {"snapshot": _snapshot(p)},
        f"Switch on {p.name} (data up to {p.max_classification}, processed in "
        f"{p.data_residency}, calls to {secrets.host_of(target_url(p.kind, p.base_url))})",
    )


def update_provider(
    session: Session, actor: Actor, provider_id: UUID, data: ProviderUpdate
) -> tuple[Provider, ChangeRequest | None]:
    _require_admin(session, actor)
    p = get_provider(session, provider_id)
    values = data.model_dump(exclude_unset=True, exclude={"confirm_in_use"})
    enable = values.pop("is_enabled", None)
    if enable is False and p.is_enabled and not data.confirm_in_use:
        _refuse_if_used(session, _model_ids(session, p), f"Switching off {p.name}", stops=True)
    level = values.get("max_classification", p.max_classification)
    justification = values.get("classification_justification", p.classification_justification)
    _guard_classification(level, justification)
    _guard_address(p.kind, values.get("base_url", p.base_url))
    before = {k: getattr(p, k) for k in values}
    for k, v in values.items():
        setattr(p, k, v)
    p.updated_by = actor.id
    changed = [k for k in values if before[k] != getattr(p, k)]
    guarded = [
        k
        for k in changed
        if k in GUARDED_FIELDS
        and not (k == "max_classification" and RANK[str(getattr(p, k))] < RANK[str(before[k])])
    ]
    switched_off = False
    if guarded:
        _cancel_pending(session, actor, p.id, f"Provider {', '.join(guarded)} changed")
        if p.is_enabled:
            p.is_enabled, switched_off = False, True
    session.flush()
    if changed or switched_off:
        changes = diff(before, {k: getattr(p, k) for k in values})
        if switched_off:
            changes["is_enabled"] = {"from": True, "to": False}
        record_event(
            session,
            actor,
            action="ai_provider.updated",
            entity_type="ai_provider",
            entity_id=p.id,
            summary=f"AI provider {p.name} updated"
            + (" and switched off until approved again" if switched_off else ""),
            changes=changes,
        )
    request = None
    if enable is False and p.is_enabled:
        p.is_enabled = False
        _cancel_pending(session, actor, p.id, "Provider switched off")
        session.flush()
        record_event(
            session,
            actor,
            action="ai_provider.updated",
            entity_type="ai_provider",
            entity_id=p.id,
            summary=f"AI provider {p.name} switched off",
            changes={"is_enabled": {"from": True, "to": False}},
        )
    elif enable is True and not p.is_enabled:
        request = _request_enable(session, actor, p)
    return p, request


def test_provider(session: Session, actor: Actor, provider_id: UUID) -> Provider:
    """Checks the address and key with a call that sends no content, and keeps the result. Works
    on a provider that is still off, so it can be tested before anyone approves it."""
    _require_admin(session, actor)
    p = get_provider(session, provider_id)
    try:
        test_connection(
            p.kind,
            p.base_url,
            secrets.resolve_for(p.secret_ref, target_url(p.kind, p.base_url)),
        )
        p.test_ok, p.test_message = True, None
    except BusinessRuleError as exc:
        p.test_ok, p.test_message = False, exc.message
    p.tested_at, p.updated_by = datetime.now(UTC), actor.id
    session.flush()
    record_event(
        session,
        actor,
        action="ai_provider.tested",
        entity_type="ai_provider",
        entity_id=p.id,
        summary=f"Connection to {p.name} tested: {'working' if p.test_ok else 'failed'}",
        changes={"ok": p.test_ok, "message": p.test_message},
    )
    return p


# ---------------------------------------------------------------- models


def _guard_capabilities(kind: str, capabilities: list[str]) -> None:
    if kind == "anthropic" and "temperature" in capabilities:
        raise ValidationFailedError("Claude models do not take a temperature")


def create_model(
    session: Session, actor: Actor, data: ModelIn
) -> tuple[AIModel, ChangeRequest | None]:
    _require_admin(session, actor)
    provider = get_provider(session, data.provider_id)
    _guard_capabilities(provider.kind, list(data.capabilities))
    m = AIModel(
        **{**data.model_dump(), "allow_refusal_fallback": False},
        created_by=actor.id,
        updated_by=actor.id,
    )
    session.add(m)
    session.flush()
    record_event(
        session,
        actor,
        action="ai_model.created",
        entity_type="ai_model",
        entity_id=m.id,
        summary=f"AI model {m.model_id} added",
        changes={"allow_refusal_fallback": m.allow_refusal_fallback},
    )
    request = (
        _request_fallback(session, actor, m, provider) if data.allow_refusal_fallback else None
    )
    return m, request


def _request_fallback(
    session: Session, actor: Actor, m: AIModel, provider: Provider
) -> ChangeRequest:
    return _open_request(
        session,
        actor,
        "enable_fallback",
        m.id,
        {},
        f"Let {provider.name} retry declined {m.model_id} requests on another of its models",
    )


def update_model(
    session: Session, actor: Actor, model_pk: UUID, data: ModelUpdate
) -> tuple[AIModel, ChangeRequest | None]:
    _require_admin(session, actor)
    m = get_model(session, model_pk)
    provider = get_provider(session, m.provider_id)
    values = data.model_dump(exclude_unset=True, exclude={"confirm_in_use"})
    # Null means "unknown" only for these; for the rest it means "leave as it is".
    nullable = {"effort", "max_input_tokens", "input_cost_per_mtok", "output_cost_per_mtok"}
    values = {k: v for k, v in values.items() if v is not None or k in nullable}
    if values.get("is_enabled") is False and m.is_enabled and not data.confirm_in_use:
        _refuse_if_used(session, [m.id], f"Switching off {m.display_name}", stops=True)
    if "capabilities" in values:
        _guard_capabilities(provider.kind, values["capabilities"])
        if "structured_output" not in values["capabilities"]:
            _refuse_if_used(session, [m.id], "Removing structured output")
    request = None
    if values.get("allow_refusal_fallback") and not m.allow_refusal_fallback:
        values.pop("allow_refusal_fallback")
        request = _request_fallback(session, actor, m, provider)
    if values.get("allow_refusal_fallback") is False:
        _cancel_pending(session, actor, m.id, "Fallback switched off")
    before: dict[str, Any] = {k: str(getattr(m, k)) for k in values}
    for k, v in values.items():
        setattr(m, k, v)
    m.updated_by = actor.id
    session.flush()
    if values:
        record_event(
            session,
            actor,
            action="ai_model.updated",
            entity_type="ai_model",
            entity_id=m.id,
            summary=f"AI model {m.model_id} updated",
            changes=diff(before, {k: str(getattr(m, k)) for k in values}),
        )
    return m, request


def _model_ids(session: Session, p: Provider) -> list[UUID]:
    return list(session.scalars(select(AIModel.id).where(AIModel.provider_id == p.id)))


def _refuse_if_used(
    session: Session, model_ids: list[UUID], what: str, *, stops: bool = False
) -> None:
    """Refuses while a task uses one of the models as its model or fallback. With ``stops`` the
    administrator may confirm and go ahead."""
    routes = session.scalars(
        select(TaskRoute).where(
            or_(TaskRoute.model_pk.in_(model_ids), TaskRoute.fallback_model_pk.in_(model_ids))
        )
    ).all()
    names = sorted(
        TASKS[r.task].name + ("" if r.model_pk in model_ids else " (fallback)") for r in routes
    )
    if not names:
        return
    effect = (
        "Choose another model there first, or confirm that they stop"
        if stops
        else "Choose another model there first"
    )
    raise ConflictError(
        f"{what} affects {', '.join(names)}. {effect}.",
        details={"tasks": names, "can_confirm": stops},
    )


def delete_model(session: Session, actor: Actor, model_pk: UUID) -> None:
    """Removes a model that no task uses. Usage history keeps the model name."""
    _require_admin(session, actor)
    m = get_model(session, model_pk)
    _refuse_if_used(session, [m.id], f"Deleting {m.display_name}")
    _cancel_pending(session, actor, m.id, "Model deleted")
    snapshot = {
        "model_id": m.model_id,
        "display_name": m.display_name,
        "provider_id": str(m.provider_id),
    }
    session.delete(m)
    session.flush()
    record_event(
        session,
        actor,
        action="ai_model.deleted",
        entity_type="ai_model",
        entity_id=model_pk,
        summary=f"AI model {snapshot['model_id']} deleted",
        changes=snapshot,
    )


def delete_provider(session: Session, actor: Actor, provider_id: UUID) -> None:
    """Removes a provider and its models, unless a task uses one of them. Usage history keeps
    the provider and model names."""
    _require_admin(session, actor)
    p = get_provider(session, provider_id)
    models = list(session.scalars(select(AIModel).where(AIModel.provider_id == p.id)))
    _refuse_if_used(session, [m.id for m in models], f"Deleting {p.name}")
    for m in models:
        _cancel_pending(session, actor, m.id, "Provider deleted")
    _cancel_pending(session, actor, p.id, "Provider deleted")
    snapshot = {
        "name": p.name,
        "kind": p.kind,
        "base_url": p.base_url,
        "secret_ref": p.secret_ref,
        "max_classification": p.max_classification,
        "models": [m.model_id for m in models],
    }
    for m in models:
        session.delete(m)
    session.delete(p)
    session.flush()
    record_event(
        session,
        actor,
        action="ai_provider.deleted",
        entity_type="ai_provider",
        entity_id=provider_id,
        summary=f"AI provider {snapshot['name']} deleted with {len(models)} model(s)",
        changes=snapshot,
    )


# ---------------------------------------------------------------- tasks and budgets


def set_task(session: Session, actor: Actor, key: str, data: TaskIn) -> list[ChangeRequest]:
    """Saves a task's settings. Limits, and removing a model, apply at once. A new model or
    fallback sends content somewhere new, so it waits for a second administrator: the requests
    are returned and the previous model stays until then."""
    _require_admin(session, actor)
    if key not in TASKS:
        raise NotFoundError("Unknown AI task")
    if data.fallback_model_pk and data.fallback_model_pk == data.model_pk:
        raise ValidationFailedError("The fallback must be a different model")
    if data.fallback_model_pk and not data.model_pk:
        raise ValidationFailedError("Choose a model before a fallback")
    route = _route(session, actor, key)
    requests: list[ChangeRequest] = []
    wanted: tuple[tuple[str, UUID | None, UUID | None], ...] = (
        ("route_task", route.model_pk, data.model_pk),
        ("set_fallback", route.fallback_model_pk, data.fallback_model_pk),
    )
    values: dict[str, Any] = {
        "temperature": data.temperature,
        "max_output_tokens": data.max_output_tokens,
        "timeout_seconds": data.timeout_seconds,
        "retry_count": data.retry_count,
        "is_enabled": data.is_active,
    }
    for action, current, model_pk in wanted:
        if model_pk != current:
            _cancel_task_requests(session, actor, key, action, keep=model_pk)
        if model_pk is None:
            values[_COLUMN[action]] = None
        elif model_pk != current:
            requests.append(_request_model(session, actor, key, action, model_pk))
    before = {k: _plain(getattr(route, k)) for k in values}
    for k, v in values.items():
        setattr(route, k, v)
    session.flush()
    changes = diff(before, {k: _plain(v) for k, v in values.items()})
    if changes:
        route.updated_by = actor.id
        session.flush()
        record_event(
            session,
            actor,
            action="ai_task.updated",
            entity_type="ai_task",
            entity_id=route.id,
            summary=f"AI settings of {TASKS[key].name} changed",
            changes=changes,
        )
    return requests


# The setting each approval fills in.
_COLUMN = {"route_task": "model_pk", "set_fallback": "fallback_model_pk"}


def _plain(value: Any) -> Any:
    """For the audit trail: 0.20 and 0.2 are the same setting."""
    if isinstance(value, Decimal):
        return float(value)
    return str(value) if isinstance(value, UUID) else value


def _route(session: Session, actor: Actor, key: str) -> TaskRoute:
    route = session.scalar(select(TaskRoute).where(TaskRoute.task == key))
    if route is None:
        route = TaskRoute(
            task=key,
            is_enabled=True,
            timeout_seconds=60,
            retry_count=1,
            created_by=actor.id,
            updated_by=actor.id,
        )
        session.add(route)
        session.flush()
    return route


def _cancel_task_requests(
    session: Session, actor: Actor, key: str, action: str, keep: UUID | None
) -> None:
    """A task has at most one open request for its model and one for its fallback."""
    for cr in session.scalars(
        select(ChangeRequest).where(
            ChangeRequest.action == action, ChangeRequest.status == "pending"
        )
    ):
        if cr.payload.get("task") == key and cr.target_id != keep:
            _close(session, actor, cr, "cancelled", "Another choice was made for this task")


def _request_model(
    session: Session, actor: Actor, key: str, action: str, model_pk: UUID
) -> ChangeRequest:
    model = get_model(session, model_pk)
    provider = get_provider(session, model.provider_id)
    if not provider.is_enabled or not model.is_enabled:
        raise BusinessRuleError("Switch on the provider and model before giving them a task")
    if "structured_output" not in model.capabilities:
        raise ValidationFailedError(
            f"{model.display_name} cannot be used: every AI task needs structured output"
        )
    target = f"{provider.name} / {model.display_name}"
    name = TASKS[key].name
    what = (
        f"Use {target} for {name}"
        if action == "route_task"
        else f"Use {target} as the fallback for {name}"
    )
    return _open_request(
        session,
        actor,
        action,
        model.id,
        {"task": key, "snapshot": _snapshot(provider)},
        f"{what} (data up to {provider.max_classification})",
    )


def _apply_model(
    session: Session, actor: Actor, key: str, action: str, model: AIModel, provider: Provider
) -> None:
    if key not in TASKS:
        raise BusinessRuleError("This AI task no longer exists")
    route = _route(session, actor, key)
    if "structured_output" not in model.capabilities:
        raise BusinessRuleError("This model can no longer be used: it needs structured output")
    other = route.fallback_model_pk if action == "route_task" else route.model_pk
    if other == model.id:
        raise BusinessRuleError("The model and its fallback must be different")
    column = _COLUMN[action]
    previous = getattr(route, column)
    setattr(route, column, model.id)
    route.updated_by = actor.id
    session.flush()
    role = "model" if action == "route_task" else "fallback"
    record_event(
        session,
        actor,
        action="ai_task.updated",
        entity_type="ai_task",
        entity_id=route.id,
        summary=f"{TASKS[key].name}: {role} is now {provider.name} / {model.model_id}",
        changes={column: {"from": _plain(previous), "to": str(model.id)}},
    )


def set_budget(session: Session, actor: Actor, data: BudgetIn) -> Budget:
    _require_admin(session, actor)
    stmt = select(Budget).where(
        Budget.project_id.is_(None)
        if data.project_id is None
        else Budget.project_id == data.project_id
    )
    budget = session.scalar(stmt)
    if budget is None:
        budget = Budget(
            project_id=data.project_id,
            monthly_token_limit=data.monthly_token_limit,
            created_by=actor.id,
            updated_by=actor.id,
        )
        session.add(budget)
    else:
        budget.monthly_token_limit, budget.updated_by = data.monthly_token_limit, actor.id
    session.flush()
    record_event(
        session,
        actor,
        action="ai_budget.set",
        entity_type="ai_budget",
        entity_id=budget.id,
        project_id=data.project_id,
        summary=f"Monthly AI token budget set to {data.monthly_token_limit}",
    )
    return budget
