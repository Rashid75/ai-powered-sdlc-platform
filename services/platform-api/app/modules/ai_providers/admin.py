"""Administration of providers, models, routes and budgets (permission ai.configure).

Safeguards (each enforced here, whatever the client does):

- every change needs ``ai.configure`` **and** MFA;
- an external provider's key is only sent to hosts the deployment allows for it
  (``APP_SECRET_HOSTS_<REF>``, see ``app.shared.secrets``); Anthropic providers have no
  editable address;
- four-eyes: switching on an external provider, routing a task to an external model and
  letting a model fall back to another model are *requested* by one administrator and applied
  only when a different administrator, with MFA, approves;
- changing an external provider's address, key or data level switches it off; switching it
  back on needs approval again;
- switching anything off is immediate (the safe direction).
"""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import BusinessRuleError, ForbiddenError, NotFoundError, ValidationFailedError
from app.modules.ai_providers.adapters import target_url
from app.modules.ai_providers.models import AIModel, Budget, ChangeRequest, Provider, TaskRoute
from app.modules.ai_providers.schemas import (
    BudgetIn,
    ModelIn,
    ModelUpdate,
    ProviderIn,
    ProviderUpdate,
)
from app.modules.ai_providers.service import RANK, TASKS, get_model, get_provider
from app.modules.audit.contracts import diff, record_event
from app.modules.identity import contracts as identity
from app.modules.identity.contracts import Permission
from app.modules.notifications import contracts as notifications
from app.shared import secrets
from app.shared.actor import Actor

LOCAL = "local_heuristic"
# Changing any of these on an external provider switches it off until approved again.
GUARDED_FIELDS = ("base_url", "secret_ref", "max_classification")


def _require_admin(session: Session, actor: Actor) -> None:
    identity.require(session, actor, Permission.AI_CONFIGURE)
    if not actor.mfa_verified:
        raise ForbiddenError("Changing AI settings requires multi-factor authentication")


def _guard_classification(kind: str, level: str, justification: str | None) -> None:
    """Sending confidential or restricted data to a model outside the platform needs a written
    justification (e.g. DPIA reference, residency approval). Always audited."""
    if kind != LOCAL and RANK[level] > RANK["internal"] and not justification:
        raise ValidationFailedError(
            "Approving an external provider above 'internal' data needs a justification "
            "(e.g. DPIA / data-residency approval reference)"
        )


def _guard_address(kind: str, base_url: str | None) -> None:
    if kind == "anthropic" and base_url:
        raise ValidationFailedError(
            "Anthropic providers always use the official endpoint; they take no base_url"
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
    """Why an external provider cannot be switched on yet (empty when it can)."""
    if p.kind == LOCAL:
        return []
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
        _guard_classification(p.kind, p.max_classification, p.classification_justification)
        p.is_enabled, p.updated_by = True, actor.id
    elif cr.action == "route_task":
        m = get_model(session, cr.target_id)
        p = get_provider(session, m.provider_id)
        if _snapshot(p) != cr.payload.get("snapshot"):
            _close(session, actor, cr, "cancelled", "Provider settings changed after the request")
            return cr
        if not p.is_enabled or not m.is_enabled:
            raise BusinessRuleError("Switch on the provider and model before routing to them")
        _apply_route(session, actor, str(cr.payload["task"]), m, p)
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
    _guard_classification(data.kind, data.max_classification, data.classification_justification)
    _guard_address(data.kind, data.base_url)
    if data.kind != LOCAL and not data.secret_ref:
        raise ValidationFailedError("External providers need a secret_ref")
    wants_on = data.is_enabled
    values = data.model_dump()
    # External providers always start switched off; switching on is a separate, approved step.
    if data.kind != LOCAL:
        values["is_enabled"] = False
    p = Provider(**values, created_by=actor.id, updated_by=actor.id)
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
    request = _request_enable(session, actor, p) if wants_on and p.kind != LOCAL else None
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
    values = data.model_dump(exclude_unset=True)
    enable = values.pop("is_enabled", None)
    level = values.get("max_classification", p.max_classification)
    justification = values.get("classification_justification", p.classification_justification)
    _guard_classification(p.kind, level, justification)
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
    if p.kind != LOCAL and guarded:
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
        if p.kind == LOCAL:
            p.is_enabled = True
            session.flush()
            record_event(
                session,
                actor,
                action="ai_provider.updated",
                entity_type="ai_provider",
                entity_id=p.id,
                summary=f"AI provider {p.name} switched on",
                changes={"is_enabled": {"from": False, "to": True}},
            )
        else:
            request = _request_enable(session, actor, p)
    return p, request


# ---------------------------------------------------------------- models


def create_model(
    session: Session, actor: Actor, data: ModelIn
) -> tuple[AIModel, ChangeRequest | None]:
    _require_admin(session, actor)
    provider = get_provider(session, data.provider_id)
    values = data.model_dump()
    wants_fallback = values["allow_refusal_fallback"] and provider.kind != LOCAL
    values["allow_refusal_fallback"] = False if wants_fallback else values["allow_refusal_fallback"]
    m = AIModel(**values, created_by=actor.id, updated_by=actor.id)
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
    request = _request_fallback(session, actor, m, provider) if wants_fallback else None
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
    values = data.model_dump(exclude_unset=True)
    request = None
    wants_fallback = values.get("allow_refusal_fallback") and not m.allow_refusal_fallback
    if wants_fallback and provider.kind != LOCAL:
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


def _routed_tasks(session: Session, model_ids: list[UUID]) -> list[str]:
    if not model_ids:
        return []
    return sorted(
        session.scalars(select(TaskRoute.task).where(TaskRoute.model_pk.in_(model_ids))).all()
    )


def _refuse_if_routed(session: Session, model_ids: list[UUID], what: str) -> None:
    tasks = _routed_tasks(session, model_ids)
    if tasks:
        names = ", ".join(t.replace("_", " ") for t in tasks)
        raise BusinessRuleError(
            f"Cannot delete {what}: it handles {names}. Route those tasks elsewhere first."
        )


def delete_model(session: Session, actor: Actor, model_pk: UUID) -> None:
    """Removes a model that no task is routed to. Usage history keeps the model name."""
    _require_admin(session, actor)
    m = get_model(session, model_pk)
    _refuse_if_routed(session, [m.id], f"model {m.model_id}")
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
    """Removes a provider and its models. The local rules engine cannot be deleted, and nothing
    routed may be deleted. Usage history keeps provider kind and model names."""
    _require_admin(session, actor)
    p = get_provider(session, provider_id)
    if p.kind == LOCAL:
        raise BusinessRuleError(
            "The local rules engine cannot be deleted: it is the fallback for every task."
        )
    models = list(session.scalars(select(AIModel).where(AIModel.provider_id == p.id)))
    _refuse_if_routed(session, [m.id for m in models], f"provider {p.name}")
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


# ---------------------------------------------------------------- routes and budgets


def set_route(
    session: Session, actor: Actor, task: str, model_pk: UUID, enabled: bool
) -> ChangeRequest | None:
    """Routing a task to the local engine (or switching a route off) applies at once; routing
    it to an external model sends requirement content out, so it needs a second admin."""
    _require_admin(session, actor)
    if task not in TASKS:
        raise ValidationFailedError(f"Unknown task {task}")
    model = get_model(session, model_pk)
    provider = get_provider(session, model.provider_id)
    if enabled and (not provider.is_enabled or not model.is_enabled):
        raise BusinessRuleError("Enable the provider and model before routing a task to them")
    if enabled and provider.kind != LOCAL:
        return _open_request(
            session,
            actor,
            "route_task",
            model.id,
            {"task": task, "snapshot": _snapshot(provider)},
            f"Send '{task.replace('_', ' ')}' to {provider.name} / {model.model_id} "
            f"(data up to {provider.max_classification})",
        )
    _apply_route(session, actor, task, model, provider, enabled)
    return None


def _apply_route(
    session: Session,
    actor: Actor,
    task: str,
    model: AIModel,
    provider: Provider,
    enabled: bool = True,
) -> TaskRoute:
    route = session.scalar(select(TaskRoute).where(TaskRoute.task == task))
    previous = None
    if route is None:
        route = TaskRoute(
            task=task,
            model_pk=model.id,
            is_enabled=enabled,
            created_by=actor.id,
            updated_by=actor.id,
        )
        session.add(route)
    else:
        previous = str(route.model_pk)
        route.model_pk, route.is_enabled, route.updated_by = model.id, enabled, actor.id
    session.flush()
    record_event(
        session,
        actor,
        action="ai_route.set",
        entity_type="ai_route",
        entity_id=route.id,
        summary=f"Task {task} routed to {provider.name} / {model.model_id}",
        changes={"model": {"from": previous, "to": str(model.id)}, "enabled": enabled},
    )
    return route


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
