"""Requirement business rules.

Key rules (domain-model.md):
- Stage and status are separate; only the workflows module moves them (``set_stage_status``).
- Items carry a confirmation state; AI output enters as ``ai_suggestion`` and only people
  confirm. Editing a confirmed item sends it back to ``draft`` for re-confirmation.
- An approved baseline is locked: nothing changes until someone starts a change, which opens a
  new minor version and reopens approval.
"""

import hashlib
import json
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.errors import BusinessRuleError, ForbiddenError, NotFoundError, ValidationFailedError
from app.modules.audit.contracts import diff, record_event
from app.modules.identity import contracts as identity
from app.modules.identity.contracts import Permission
from app.modules.notifications import contracts as notifications
from app.modules.policies import contracts as policies
from app.modules.projects import contracts as projects
from app.modules.requirements import repository
from app.modules.requirements.domain import ITEM_PREFIX
from app.modules.requirements.models import (
    Finding,
    ItemSource,
    QualityReport,
    Requirement,
    RequirementItem,
    RequirementVersion,
    TraceLink,
)
from app.modules.requirements.schemas import (
    ItemCreate,
    ItemUpdate,
    RequirementCreate,
    RequirementDelete,
    RequirementUpdate,
    SourceIn,
    TraceLinkIn,
    validate_body,
)
from app.shared.actor import Actor
from app.shared.db.keys import format_key, next_number

ACTIVE_STATES = ("draft", "ai_suggestion", "stakeholder_confirmed", "approved")


# ---------------------------------------------------------------- access helpers


def get_for(session: Session, actor: Actor, requirement_id: UUID) -> Requirement:
    req = repository.get(session, requirement_id)
    if req is None or not identity.has_permission(
        session, actor, Permission.PROJECT_VIEW, req.project_id
    ):
        raise NotFoundError("Requirement not found")
    return req


def require_perm(session: Session, actor: Actor, req: Requirement, perm: Permission) -> None:
    identity.require(session, actor, perm, req.project_id)


# Statuses whose record must stay: an approved baseline is changed through a change request, and
# one awaiting review or sign-off is withdrawn by requesting changes first.
_UNDELETABLE = {"approved": "is an approved baseline", "in_review": "is awaiting review"}


def delete(session: Session, actor: Actor, requirement_id: UUID, data: RequirementDelete) -> None:
    """Soft delete by a project manager: hidden and closed to everyone, every record kept, and
    restorable from the project's deleted requirements."""
    req = get_for(session, actor, requirement_id)
    require_perm(session, actor, req, Permission.PROJECT_MANAGE)
    projects.ensure_active(session, actor, req.project_id)
    reason = _UNDELETABLE.get(req.status) or ("is locked" if req.is_locked else None)
    if reason:
        raise BusinessRuleError(f"{req.key} {reason} and cannot be deleted")
    if data.confirm_key.strip().upper() != req.key:
        raise BusinessRuleError(f"Type the requirement key {req.key} to confirm")
    req.deleted_at, req.deleted_by = datetime.now(UTC), actor.id
    req.delete_reason, req.updated_by = data.reason.strip(), actor.id
    session.flush()
    record_event(
        session,
        actor,
        action="requirement.deleted",
        entity_type="requirement",
        entity_id=req.id,
        project_id=req.project_id,
        summary=f"Deleted {req.key}",
        metadata={"reason": req.delete_reason, "status": req.status, "stage": req.stage},
    )


def list_deleted(session: Session, actor: Actor, project_id: UUID) -> list[Requirement]:
    projects.get_visible_project(session, actor, project_id)
    identity.require(session, actor, Permission.PROJECT_MANAGE, project_id)
    return list(repository.list_deleted(session, project_id))


def restore(session: Session, actor: Actor, requirement_id: UUID) -> Requirement:
    """Brings a deleted requirement back exactly as it was."""
    req = repository.get_deleted(session, requirement_id)
    if req is None or not identity.has_permission(
        session, actor, Permission.PROJECT_VIEW, req.project_id
    ):
        raise NotFoundError("Deleted requirement not found")
    identity.require(session, actor, Permission.PROJECT_MANAGE, req.project_id)
    projects.ensure_active(session, actor, req.project_id)
    req.deleted_at = req.deleted_by = req.delete_reason = None
    req.updated_by = actor.id
    session.flush()
    record_event(
        session,
        actor,
        action="requirement.restored",
        entity_type="requirement",
        entity_id=req.id,
        project_id=req.project_id,
        summary=f"Restored {req.key}",
    )
    return req


def ensure_editable(req: Requirement) -> None:
    if req.is_locked:
        raise BusinessRuleError(
            f"{req.key} v{req.current_version_label} is an approved baseline. "
            "Start a change to edit it."
        )
    if req.status == "rejected":
        raise BusinessRuleError(f"{req.key} was rejected and can no longer be changed")
    if req.status == "in_review":
        what = "sign-off" if req.stage == "approval" else "review"
        raise BusinessRuleError(f"{req.key} is awaiting {what}; request changes first")


# ---------------------------------------------------------------- requirements


def create(
    session: Session, actor: Actor, project_id: UUID, data: RequirementCreate
) -> Requirement:
    projects.ensure_active(session, actor, project_id)
    identity.require(session, actor, Permission.REQUIREMENT_CREATE, project_id)
    if data.template_id:
        template = policies.get_template(session, data.template_id)
        if template.requirement_type != data.requirement_type:
            raise ValidationFailedError("The template does not match the requirement type")
    else:
        found = policies.active_template_for_type(session, data.requirement_type)
        if found is None:
            raise ValidationFailedError(f"No active template for type {data.requirement_type}")
        template = found
    owner_id = data.owner_id or actor.id
    if not identity.is_project_member(session, owner_id, project_id):
        raise ValidationFailedError("The owner must be a project member")

    number = next_number(session, Requirement.number, Requirement.project_id, project_id, "req")
    req = Requirement(
        project_id=project_id,
        number=number,
        key=format_key("REQ", number),
        title=data.title,
        description=data.description,
        business_objective=data.business_objective,
        requirement_type=data.requirement_type,
        template_id=template.id,
        intake_channel=data.intake_channel,
        priority=data.priority,
        owner_id=owner_id,
        target_release=data.target_release,
        due_date=data.due_date,
        stage="intake",
        status="draft",
        current_version_label="0.1",
        created_by=actor.id,
        updated_by=actor.id,
    )
    session.add(req)
    session.flush()
    _new_version(session, actor, req, major=0, minor=1, status="draft", reason="Initial draft")
    record_event(
        session,
        actor,
        action="requirement.created",
        entity_type="requirement",
        entity_id=req.id,
        project_id=project_id,
        summary=f"Created {req.key} - {req.title}",
        changes={
            "requirement_type": req.requirement_type,
            "template": f"{template.code} v{template.version}",
            "intake_channel": req.intake_channel,
        },
    )
    return req


def update(
    session: Session, actor: Actor, requirement_id: UUID, data: RequirementUpdate
) -> Requirement:
    req = get_for(session, actor, requirement_id)
    require_perm(session, actor, req, Permission.REQUIREMENT_EDIT)
    ensure_editable(req)
    values = data.model_dump(exclude_unset=True)
    if "owner_id" in values and not identity.is_project_member(
        session, values["owner_id"], req.project_id
    ):
        raise ValidationFailedError("The owner must be a project member")
    before = {k: _plain(getattr(req, k)) for k in values}
    for key, value in values.items():
        setattr(req, key, value)
    req.updated_by = actor.id
    session.flush()
    changes = diff(before, {k: _plain(getattr(req, k)) for k in values})
    if changes:
        record_event(
            session,
            actor,
            action="requirement.updated",
            entity_type="requirement",
            entity_id=req.id,
            project_id=req.project_id,
            summary=f"Updated {req.key}",
            changes=changes,
        )
    if "owner_id" in changes:
        notifications.notify(
            session,
            actor,
            [req.owner_id],
            kind="requirement.owner_changed",
            title=f"You now own {req.key}: {req.title}"[:200],
            link=f"/requirements/{req.id}",
            project_id=req.project_id,
            entity_type="requirement",
            entity_id=req.id,
        )
    return req


def set_stage_status(
    session: Session,
    actor: Actor,
    req: Requirement,
    *,
    stage: str | None,
    status: str | None,
    reason: str,
) -> None:
    """Only called by the workflows module (deterministic orchestrator)."""
    before = {"stage": req.stage, "status": req.status}
    if stage:
        req.stage = stage
    if status:
        req.status = status
    req.updated_by = actor.id
    session.flush()
    changes = diff(before, {"stage": req.stage, "status": req.status})
    if changes:
        record_event(
            session,
            actor,
            action="requirement.transitioned",
            entity_type="requirement",
            entity_id=req.id,
            project_id=req.project_id,
            summary=f"{req.key}: {before['stage']}/{before['status']} -> {req.stage}/{req.status}",
            changes=changes,
            metadata={"reason": reason},
        )


def recompute_completeness(session: Session, req: Requirement) -> int:
    """Share of the template's mandatory sections covered by at least one confirmed item."""
    template = policies.get_template(session, req.template_id)
    sections = [s.key for s in template.mandatory_sections]
    if not sections:
        req.completeness = 100
        return 100
    covered = {
        i.section
        for i in repository.items(session, req.id)
        if i.section and i.confirmation_state in ("stakeholder_confirmed", "approved")
    }
    req.completeness = round(100 * len(covered & set(sections)) / len(sections))
    return req.completeness


# ---------------------------------------------------------------- items


def _add_item(
    session: Session,
    actor: Actor,
    req: Requirement,
    *,
    item_type: str,
    title: str,
    body: dict[str, Any],
    section: str | None,
    priority: str | None,
    parent_id: UUID | None,
    state: str,
    origin: str,
    agent_run_id: UUID | None = None,
    confidence: float | None = None,
    sources: Sequence[SourceIn] = (),
) -> RequirementItem:
    if parent_id is not None:
        parent = repository.get_item(session, parent_id)
        if parent is None or parent.requirement_id != req.id:
            raise ValidationFailedError("Parent item not found in this requirement")
        if item_type == "acceptance_criterion" and parent.item_type != "user_story":
            raise ValidationFailedError("Acceptance criteria must belong to a user story")
    elif item_type == "acceptance_criterion":
        raise ValidationFailedError("Acceptance criteria must belong to a user story (parent_id)")
    number = next_number(
        session,
        RequirementItem.number,
        RequirementItem.requirement_id,
        req.id,
        f"item-{item_type}",
        RequirementItem.item_type == item_type,
    )
    item = RequirementItem(
        requirement_id=req.id,
        item_type=item_type,
        number=number,
        key=format_key(ITEM_PREFIX[item_type], number, 3 if item_type != "business_rule" else 2),
        title=title,
        body=body,
        section=section,
        priority=priority,
        parent_id=parent_id,
        confirmation_state=state,
        origin=origin,
        agent_run_id=agent_run_id,
        confidence=confidence,
        sort_order=number,
        created_by=actor.id,
        updated_by=actor.id,
    )
    session.add(item)
    session.flush()
    for src in sources:
        session.add(
            ItemSource(
                item_id=item.id,
                source_type=src.source_type,
                source_id=src.source_id,
                reference=src.reference,
                excerpt=src.excerpt,
                created_by=actor.id,
            )
        )
    session.flush()
    return item


def add_item(
    session: Session, actor: Actor, requirement_id: UUID, data: ItemCreate
) -> RequirementItem:
    req = get_for(session, actor, requirement_id)
    require_perm(session, actor, req, Permission.REQUIREMENT_EDIT)
    ensure_editable(req)
    item = _add_item(
        session,
        actor,
        req,
        item_type=data.item_type,
        title=data.title,
        body=data.body,
        section=data.section,
        priority=data.priority,
        parent_id=data.parent_id,
        state="draft",
        origin="manual",
        sources=data.sources,
    )
    record_event(
        session,
        actor,
        action="item.created",
        entity_type="requirement_item",
        entity_id=item.id,
        project_id=req.project_id,
        summary=f"{req.key}: added {item.key} {item.title[:80]}",
        metadata={"requirement_id": str(req.id), "origin": "manual"},
    )
    return item


def add_generated_items(
    session: Session,
    actor: Actor,
    req: Requirement,
    items: Sequence[dict[str, Any]],
    *,
    origin: str,
    agent_run_id: UUID | None,
) -> list[RequirementItem]:
    """Store AI/document/import output as unconfirmed suggestions.

    Each dict: item_type, title, body, section?, priority?, parent_ref? (index of an earlier item
    in the same list), confidence?, sources? (list of SourceIn dicts).
    """
    ensure_editable(req)
    created: list[RequirementItem] = []
    # Machine-generated content is a suggestion; imported source text a person chose is a draft.
    state = "ai_suggestion" if origin == "ai" else "draft"
    for raw in items:
        item_type = raw["item_type"]
        parent_id = None
        if raw.get("parent_ref") is not None:
            parent_id = created[int(raw["parent_ref"])].id
        elif raw.get("parent_id") is not None:
            parent_id = raw["parent_id"]
        created.append(
            _add_item(
                session,
                actor,
                req,
                item_type=item_type,
                title=str(raw["title"])[:300],
                body=validate_body(item_type, raw.get("body") or {}),
                section=raw.get("section"),
                priority=raw.get("priority"),
                parent_id=parent_id,
                state=state,
                origin=origin,
                agent_run_id=agent_run_id,
                confidence=raw.get("confidence"),
                sources=[SourceIn.model_validate(s) for s in raw.get("sources", [])],
            )
        )
    if created:
        record_event(
            session,
            actor,
            action="item.generated",
            entity_type="requirement",
            entity_id=req.id,
            project_id=req.project_id,
            summary=f"{req.key}: {len(created)} {origin} suggestions added",
            metadata={
                "agent_run_id": str(agent_run_id) if agent_run_id else None,
                "keys": [i.key for i in created],
            },
        )
    return created


def _owned_item(session: Session, req: Requirement, item_id: UUID) -> RequirementItem:
    item = repository.get_item(session, item_id)
    if item is None or item.requirement_id != req.id:
        raise NotFoundError("Item not found")
    return item


def update_item(
    session: Session, actor: Actor, requirement_id: UUID, item_id: UUID, data: ItemUpdate
) -> RequirementItem:
    req = get_for(session, actor, requirement_id)
    require_perm(session, actor, req, Permission.REQUIREMENT_EDIT)
    ensure_editable(req)
    item = _owned_item(session, req, item_id)
    if item.confirmation_state == "rejected":
        raise BusinessRuleError("Rejected items cannot be edited")
    values = data.model_dump(exclude_unset=True)
    if "body" in values and values["body"] is not None:
        values["body"] = validate_body(item.item_type, values["body"])
    before = {k: _plain(getattr(item, k)) for k in values} | {
        "confirmation_state": item.confirmation_state
    }
    for key, value in values.items():
        setattr(item, key, value)
    if item.confirmation_state in ("stakeholder_confirmed", "approved"):
        # Content changed after confirmation: it must be confirmed again.
        item.confirmation_state, item.confirmed_by, item.confirmed_at = "draft", None, None
    item.updated_by = actor.id
    session.flush()
    after = {k: _plain(getattr(item, k)) for k in values} | {
        "confirmation_state": item.confirmation_state
    }
    record_event(
        session,
        actor,
        action="item.updated",
        entity_type="requirement_item",
        entity_id=item.id,
        project_id=req.project_id,
        summary=f"{req.key}: edited {item.key}",
        changes=diff(before, after),
    )
    recompute_completeness(session, req)
    return item


def requested_by_actor(item: RequirementItem, actor: Actor) -> bool:
    """True when ``actor`` started the AI run that generated ``item``.

    AI items are created under the identity of the person who started the run, so
    ``created_by`` is the requester. Rejecting your own suggestions stays allowed."""
    return item.origin == "ai" and item.created_by == actor.id


def confirm_items(
    session: Session, actor: Actor, requirement_id: UUID, item_ids: Sequence[UUID], note: str | None
) -> list[RequirementItem]:
    req = get_for(session, actor, requirement_id)
    require_perm(session, actor, req, Permission.REQUIREMENT_CONFIRM)
    ensure_editable(req)
    now = datetime.now(UTC)
    items = [_owned_item(session, req, i) for i in item_ids]
    own = [i.key for i in items if requested_by_actor(i, actor)]
    if own:
        # Maker-checker for AI output: whoever asked for the suggestions does not confirm them.
        raise ForbiddenError(
            f"You started the AI run that suggested {', '.join(own)}; "
            "another editor or a subject-matter expert must confirm it"
        )
    for item in items:
        if item.confirmation_state == "rejected":
            raise BusinessRuleError(f"{item.key} was rejected; it cannot be confirmed")
        item.confirmation_state = "stakeholder_confirmed"
        item.confirmed_by, item.confirmed_at, item.confirmation_note = actor.id, now, note
        item.updated_by = actor.id
    session.flush()
    record_event(
        session,
        actor,
        action="item.confirmed",
        entity_type="requirement",
        entity_id=req.id,
        project_id=req.project_id,
        summary=f"{req.key}: confirmed {', '.join(i.key for i in items)}",
        metadata={
            "note": note,
            "keys": [i.key for i in items],
            "agent_runs": sorted({str(i.agent_run_id) for i in items if i.agent_run_id}),
        },
    )
    recompute_completeness(session, req)
    return items


def reject_items(
    session: Session, actor: Actor, requirement_id: UUID, item_ids: Sequence[UUID], reason: str
) -> list[RequirementItem]:
    req = get_for(session, actor, requirement_id)
    require_perm(session, actor, req, Permission.REQUIREMENT_CONFIRM)
    ensure_editable(req)
    items = [_owned_item(session, req, i) for i in item_ids]
    for item in items:
        item.confirmation_state, item.rejected_reason, item.updated_by = (
            "rejected",
            reason,
            actor.id,
        )
    session.flush()
    record_event(
        session,
        actor,
        action="item.rejected",
        entity_type="requirement",
        entity_id=req.id,
        project_id=req.project_id,
        summary=f"{req.key}: rejected {', '.join(i.key for i in items)}",
        metadata={
            "reason": reason,
            "keys": [i.key for i in items],
            "agent_runs": sorted({str(i.agent_run_id) for i in items if i.agent_run_id}),
        },
    )
    recompute_completeness(session, req)
    return items


def add_source(
    session: Session, actor: Actor, requirement_id: UUID, item_id: UUID, data: SourceIn
) -> ItemSource:
    req = get_for(session, actor, requirement_id)
    require_perm(session, actor, req, Permission.REQUIREMENT_EDIT)
    ensure_editable(req)
    item = _owned_item(session, req, item_id)
    src = ItemSource(
        item_id=item.id,
        source_type=data.source_type,
        source_id=data.source_id,
        reference=data.reference,
        excerpt=data.excerpt,
        created_by=actor.id,
    )
    session.add(src)
    session.flush()
    record_event(
        session,
        actor,
        action="item.source_added",
        entity_type="requirement_item",
        entity_id=item.id,
        project_id=req.project_id,
        summary=f"{req.key}: source added to {item.key} ({data.reference[:80]})",
    )
    return src


# ---------------------------------------------------------------- findings


def add_findings(
    session: Session,
    actor: Actor,
    req: Requirement,
    findings: Sequence[dict[str, Any]],
    *,
    origin: str,
    agent_run_id: UUID | None,
) -> list[Finding]:
    created = []
    for f in findings:
        finding = Finding(
            requirement_id=req.id,
            kind=f["kind"],
            title=str(f["title"])[:200] if f.get("title") else None,
            text=str(f["text"])[:4000],
            severity=f.get("severity", "medium"),
            section=f.get("section"),
            origin=origin,
            agent_run_id=agent_run_id,
            citations=list(f.get("citations") or []),
            created_by=actor.id,
            updated_by=actor.id,
        )
        session.add(finding)
        created.append(finding)
    session.flush()
    return created


def update_finding(
    session: Session,
    actor: Actor,
    requirement_id: UUID,
    finding_id: UUID,
    status: str,
    note: str | None,
) -> Finding:
    req = get_for(session, actor, requirement_id)
    require_perm(session, actor, req, Permission.REQUIREMENT_EDIT)
    finding = session.get(Finding, finding_id)
    if finding is None or finding.requirement_id != req.id:
        raise NotFoundError("Finding not found")
    before = finding.status
    finding.status, finding.resolution_note, finding.updated_by = status, note, actor.id
    session.flush()
    record_event(
        session,
        actor,
        action="finding.updated",
        entity_type="finding",
        entity_id=finding.id,
        project_id=req.project_id,
        summary=f"{req.key}: finding {before} -> {status}",
        changes={"status": {"from": before, "to": status}},
        metadata={"note": note},
    )
    return finding


# ---------------------------------------------------------------- versions / baseline


def build_snapshot(session: Session, req: Requirement) -> dict[str, Any]:
    items = [i for i in repository.items(session, req.id) if i.confirmation_state != "rejected"]
    keys = {i.id: i.key for i in items}
    sources = repository.sources_for(session, [i.id for i in items])
    links = repository.trace_links(session, req.id)
    template = policies.get_template(session, req.template_id)
    return {
        "requirement": {
            "key": req.key,
            "title": req.title,
            "description": req.description,
            "business_objective": req.business_objective,
            "requirement_type": req.requirement_type,
            "priority": req.priority,
            "target_release": req.target_release,
            "template": {"code": template.code, "version": template.version},
        },
        "items": [
            {
                "key": i.key,
                "type": i.item_type,
                "title": i.title,
                "body": i.body,
                "section": i.section,
                "priority": i.priority,
                "state": i.confirmation_state,
                "parent": keys.get(i.parent_id) if i.parent_id else None,
                "sources": [
                    {"type": s.source_type, "reference": s.reference} for s in sources.get(i.id, [])
                ],
            }
            for i in items
        ],
        "trace_links": [
            {
                "from": keys.get(link.from_item_id),
                "kind": link.target_kind,
                "to": keys.get(link.target_item_id) if link.target_item_id else link.target_ref,
                "type": link.link_type,
            }
            for link in links
        ],
    }


def _hash(snapshot: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(snapshot, sort_keys=True, default=str).encode()).hexdigest()


def _new_version(
    session: Session,
    actor: Actor,
    req: Requirement,
    *,
    major: int,
    minor: int,
    status: str,
    reason: str | None,
) -> RequirementVersion:
    snapshot = build_snapshot(session, req)
    version = RequirementVersion(
        requirement_id=req.id,
        label=f"{major}.{minor}",
        major=major,
        minor=minor,
        status=status,
        snapshot=snapshot,
        content_hash=_hash(snapshot),
        change_reason=reason,
        created_by=actor.id,
        updated_by=actor.id,
    )
    session.add(version)
    session.flush()
    return version


def current_version(session: Session, req: Requirement) -> RequirementVersion:
    version = repository.version_by_label(session, req.id, req.current_version_label)
    if version is None:  # pragma: no cover - created with the requirement
        raise NotFoundError("Version not found")
    return version


def freeze_for_approval(session: Session, actor: Actor, req: Requirement) -> RequirementVersion:
    """Refresh the current draft version's snapshot and mark it in approval."""
    version = current_version(session, req)
    if version.status == "approved":
        raise BusinessRuleError("This version is already approved")
    version.snapshot = build_snapshot(session, req)
    version.content_hash = _hash(version.snapshot)
    version.status, version.updated_by = "in_approval", actor.id
    session.flush()
    record_event(
        session,
        actor,
        action="version.submitted",
        entity_type="requirement_version",
        entity_id=version.id,
        project_id=req.project_id,
        summary=f"{req.key} v{version.label} submitted for approval",
        metadata={"content_hash": version.content_hash},
    )
    return version


def reopen_draft(session: Session, actor: Actor, req: Requirement) -> None:
    version = current_version(session, req)
    if version.status == "in_approval":
        version.status, version.updated_by = "draft", actor.id
        session.flush()


def approve_baseline(session: Session, actor: Actor, req: Requirement) -> RequirementVersion:
    """All sign-offs collected: lock the version as the baseline (called by workflows)."""
    version = current_version(session, req)
    current = build_snapshot(session, req)
    if _hash(current) != version.content_hash:
        raise BusinessRuleError("Content changed after submission; resubmit for approval")
    now = datetime.now(UTC)
    for item in repository.items(session, req.id):
        if item.confirmation_state == "stakeholder_confirmed":
            item.confirmation_state, item.updated_by = "approved", actor.id
    if version.major == 0:
        # First approval becomes v1.0.
        version.label, version.major, version.minor = "1.0", 1, 0
        req.current_version_label = "1.0"
    for old in repository.versions(session, req.id):
        if old.status == "approved" and old.id != version.id:
            old.status = "superseded"
    version.snapshot = build_snapshot(session, req)
    version.content_hash = _hash(version.snapshot)
    version.status, version.approved_at, version.updated_by = "approved", now, actor.id
    req.baseline_version_id, req.is_locked = version.id, True
    session.flush()
    record_event(
        session,
        actor,
        action="version.baselined",
        entity_type="requirement_version",
        entity_id=version.id,
        project_id=req.project_id,
        summary=f"{req.key} v{version.label} approved and locked as baseline",
        metadata={"content_hash": version.content_hash},
    )
    return version


def start_change(
    session: Session, actor: Actor, requirement_id: UUID, reason: str
) -> RequirementVersion:
    req = get_for(session, actor, requirement_id)
    require_perm(session, actor, req, Permission.REQUIREMENT_EDIT)
    if not req.is_locked:
        raise BusinessRuleError("There is no locked baseline to change")
    base = current_version(session, req)
    req.is_locked = False
    # Items go back to confirmed (not approved): the change must be approved again.
    for item in repository.items(session, req.id):
        if item.confirmation_state == "approved":
            item.confirmation_state = "stakeholder_confirmed"
    version = _new_version(
        session, actor, req, major=base.major, minor=base.minor + 1, status="draft", reason=reason
    )
    req.current_version_label = version.label
    req.stage, req.status, req.updated_by = "consolidation", "draft", actor.id
    session.flush()
    record_event(
        session,
        actor,
        action="version.change_started",
        entity_type="requirement_version",
        entity_id=version.id,
        project_id=req.project_id,
        summary=f"{req.key}: change started from v{base.label} to v{version.label}",
        metadata={"reason": reason, "baseline": base.label},
    )
    return version


def compare(
    snapshot_a: dict[str, Any], snapshot_b: dict[str, Any]
) -> tuple[list[Any], list[Any], list[Any]]:
    a = {i["key"]: i for i in snapshot_a.get("items", [])}
    b = {i["key"]: i for i in snapshot_b.get("items", [])}
    added = [b[k] for k in sorted(set(b) - set(a))]
    removed = [a[k] for k in sorted(set(a) - set(b))]
    changed = [
        {"key": k, "from": a[k], "to": b[k]}
        for k in sorted(set(a) & set(b))
        if {**a[k], "state": None} != {**b[k], "state": None}
    ]
    return added, removed, changed


# ---------------------------------------------------------------- trace links


def add_trace_link(
    session: Session, actor: Actor, requirement_id: UUID, data: TraceLinkIn
) -> TraceLink:
    req = get_for(session, actor, requirement_id)
    require_perm(session, actor, req, Permission.REQUIREMENT_EDIT)
    ensure_editable(req)
    source = _owned_item(session, req, data.from_item_id)
    if data.target_item_id:
        _owned_item(session, req, data.target_item_id)
    link = TraceLink(
        requirement_id=req.id,
        from_item_id=source.id,
        target_kind=data.target_kind,
        target_item_id=data.target_item_id,
        target_ref=data.target_ref,
        link_type=data.link_type,
        created_by=actor.id,
        updated_by=actor.id,
    )
    session.add(link)
    session.flush()
    record_event(
        session,
        actor,
        action="trace_link.created",
        entity_type="requirement",
        entity_id=req.id,
        project_id=req.project_id,
        summary=f"{req.key}: {source.key} {data.link_type} {data.target_ref or data.target_kind}",
    )
    return link


def delete_trace_link(session: Session, actor: Actor, requirement_id: UUID, link_id: UUID) -> None:
    req = get_for(session, actor, requirement_id)
    require_perm(session, actor, req, Permission.REQUIREMENT_EDIT)
    ensure_editable(req)
    link = session.get(TraceLink, link_id)
    if link is None or link.requirement_id != req.id:
        raise NotFoundError("Trace link not found")
    session.delete(link)
    session.flush()
    record_event(
        session,
        actor,
        action="trace_link.deleted",
        entity_type="requirement",
        entity_id=req.id,
        project_id=req.project_id,
        summary=f"{req.key}: trace link removed",
    )


# ---------------------------------------------------------------- quality


def record_quality_report(
    session: Session,
    actor: Actor,
    req: Requirement,
    *,
    overall: int,
    dimensions: list[dict[str, Any]],
    issues: list[dict[str, Any]],
    agent_run_id: UUID | None,
) -> QualityReport:
    report = QualityReport(
        requirement_id=req.id,
        version_label=req.current_version_label,
        overall_score=overall,
        dimensions=dimensions,
        issues=issues,
        agent_run_id=agent_run_id,
        created_by=actor.id,
    )
    session.add(report)
    session.flush()
    record_event(
        session,
        actor,
        action="quality.reported",
        entity_type="requirement",
        entity_id=req.id,
        project_id=req.project_id,
        summary=f"{req.key}: quality score {overall}",
        metadata={"issues": len(issues)},
    )
    return report


def _plain(value: Any) -> Any:
    if isinstance(value, (UUID, datetime)):
        return str(value)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value
