"""Public interface of the requirements module."""

# ``validate_item_body(item_type, body)`` raises pydantic.ValidationError on invalid bodies.

import re
from collections.abc import Sequence
from datetime import date, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.modules.requirements import repository, service
from app.modules.requirements.models import Finding, Requirement, RequirementItem
from app.shared.actor import Actor


class RequirementSummary(BaseModel):
    id: UUID
    project_id: UUID
    key: str
    title: str
    description: str
    business_objective: str | None
    requirement_type: str
    template_id: UUID
    stage: str
    status: str
    priority: str
    owner_id: UUID
    due_date: date | None
    current_version_label: str
    baseline_version_id: UUID | None
    is_locked: bool
    completeness: int
    updated_at: datetime


class ItemSummary(BaseModel):
    id: UUID
    key: str
    item_type: str
    title: str
    body: dict[str, Any]
    section: str | None
    priority: str | None
    confirmation_state: str
    origin: str
    parent_id: UUID | None
    agent_run_id: UUID | None
    source_count: int = 0


class FindingSummary(BaseModel):
    id: UUID
    kind: str
    title: str | None = None
    text: str
    severity: str
    section: str | None
    status: str
    question_id: UUID | None


class VersionSummary(BaseModel):
    id: UUID
    label: str
    status: str
    content_hash: str
    approved_at: datetime | None


class QualitySummary(BaseModel):
    overall_score: int
    version_label: str
    dimensions: list[dict[str, Any]]
    issues: list[dict[str, Any]]
    created_at: datetime


def _req(r: Requirement) -> RequirementSummary:
    return RequirementSummary.model_validate(r, from_attributes=True)


def _load(session: Session, requirement_id: UUID) -> Requirement:
    req = repository.get(session, requirement_id)
    if req is None:
        raise NotFoundError("Requirement not found")
    return req


def get_requirement(session: Session, actor: Actor, requirement_id: UUID) -> RequirementSummary:
    """Requirement if the actor can see its project (NotFoundError otherwise)."""
    return _req(service.get_for(session, actor, requirement_id))


def load_requirement(session: Session, requirement_id: UUID) -> RequirementSummary:
    """No access check: for background jobs that already checked access when queued."""
    return _req(_load(session, requirement_id))


def requirements_by_ids(session: Session, ids: Sequence[UUID]) -> dict[UUID, RequirementSummary]:
    if not ids:
        return {}
    rows = session.scalars(select(Requirement).where(Requirement.id.in_(list(set(ids))))).all()
    return {r.id: _req(r) for r in rows}


def requirements_for_projects(
    session: Session, project_ids: Sequence[UUID] | None
) -> list[RequirementSummary]:
    stmt = select(Requirement)
    if project_ids is not None:
        stmt = stmt.where(Requirement.project_id.in_(list(project_ids)))
    return [
        _req(r) for r in session.scalars(stmt.order_by(Requirement.updated_at.desc()).limit(500))
    ]


def ensure_editable(session: Session, requirement_id: UUID) -> None:
    service.ensure_editable(_load(session, requirement_id))


def set_stage_status(
    session: Session,
    actor: Actor,
    requirement_id: UUID,
    *,
    stage: str | None = None,
    status: str | None = None,
    reason: str,
) -> RequirementSummary:
    req = _load(session, requirement_id)
    service.set_stage_status(session, actor, req, stage=stage, status=status, reason=reason)
    return _req(req)


def list_items(
    session: Session,
    requirement_id: UUID,
    *,
    item_types: Sequence[str] | None = None,
    include_rejected: bool = False,
) -> list[ItemSummary]:
    rows = [
        i
        for i in repository.items(session, requirement_id, include_rejected=include_rejected)
        if item_types is None or i.item_type in item_types
    ]
    sources = repository.sources_for(session, [i.id for i in rows])
    return [
        ItemSummary.model_validate(i, from_attributes=True).model_copy(
            update={"source_count": len(sources.get(i.id, []))}
        )
        for i in rows
    ]


def add_generated_items(
    session: Session,
    actor: Actor,
    requirement_id: UUID,
    items: Sequence[dict[str, Any]],
    *,
    origin: str,
    agent_run_id: UUID | None,
) -> list[ItemSummary]:
    req = _load(session, requirement_id)
    created = service.add_generated_items(
        session, actor, req, items, origin=origin, agent_run_id=agent_run_id
    )
    return [ItemSummary.model_validate(i, from_attributes=True) for i in created]


def add_findings(
    session: Session,
    actor: Actor,
    requirement_id: UUID,
    findings: Sequence[dict[str, Any]],
    *,
    origin: str,
    agent_run_id: UUID | None,
) -> list[FindingSummary]:
    req = _load(session, requirement_id)
    created = service.add_findings(
        session, actor, req, findings, origin=origin, agent_run_id=agent_run_id
    )
    return [FindingSummary.model_validate(f, from_attributes=True) for f in created]


def link_finding_to_question(session: Session, finding_id: UUID, question_id: UUID) -> None:
    finding = session.get(Finding, finding_id)
    if finding is not None:
        finding.question_id = question_id
        session.flush()


def get_finding(session: Session, requirement_id: UUID, finding_id: UUID) -> FindingSummary:
    finding = session.get(Finding, finding_id)
    if finding is None or finding.requirement_id != requirement_id:
        raise NotFoundError("Finding not found")
    return FindingSummary.model_validate(finding, from_attributes=True)


def similar_requirements(
    session: Session, requirement_id: UUID, *, limit: int = 3
) -> list[RequirementSummary]:
    """Earlier requirements in the same project with the most title/description words in common.

    Deterministic word overlap, no model call; only requirements the caller can already see
    (same project) are compared."""
    req = _load(session, requirement_id)

    def words(text: str) -> set[str]:
        return {w for w in re.findall(r"[a-z]{4,}", text.lower()) if w not in _STOP_WORDS}

    mine = words(f"{req.title} {req.description}")
    scored = []
    for other in session.scalars(
        select(Requirement).where(
            Requirement.project_id == req.project_id, Requirement.id != req.id
        )
    ):
        overlap = len(mine & words(f"{other.title} {other.description}"))
        if overlap >= 2:
            scored.append((overlap, other.created_at, other))
    scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
    return [_req(r) for _, _, r in scored[:limit]]


_STOP_WORDS = frozenset(
    {
        "that",
        "this",
        "with",
        "from",
        "they",
        "their",
        "should",
        "must",
        "will",
        "have",
        "need",
        "users",
        "user",
        "into",
        "then",
        "when",
        "which",
        "each",
        "also",
        "able",
        "allow",
    }
)


def list_findings(
    session: Session, requirement_id: UUID, *, open_only: bool = False
) -> list[FindingSummary]:
    return [
        FindingSummary.model_validate(f, from_attributes=True)
        for f in repository.findings(session, requirement_id)
        if not open_only or f.status == "open"
    ]


def resolve_findings_for_question(session: Session, actor: Actor, question_id: UUID) -> None:
    for finding in session.scalars(
        select(Finding).where(Finding.question_id == question_id, Finding.status == "open")
    ):
        finding.status, finding.updated_by = "resolved", actor.id
        finding.resolution_note = "Answered through the linked clarification question"
    session.flush()


def current_version(session: Session, requirement_id: UUID) -> VersionSummary:
    return VersionSummary.model_validate(
        service.current_version(session, _load(session, requirement_id)), from_attributes=True
    )


def freeze_for_approval(session: Session, actor: Actor, requirement_id: UUID) -> VersionSummary:
    v = service.freeze_for_approval(session, actor, _load(session, requirement_id))
    return VersionSummary.model_validate(v, from_attributes=True)


def reopen_draft(session: Session, actor: Actor, requirement_id: UUID) -> None:
    service.reopen_draft(session, actor, _load(session, requirement_id))


def approve_baseline(session: Session, actor: Actor, requirement_id: UUID) -> VersionSummary:
    v = service.approve_baseline(session, actor, _load(session, requirement_id))
    return VersionSummary.model_validate(v, from_attributes=True)


def content_hash(session: Session, requirement_id: UUID) -> str:
    """Hash of the requirement's content as it is now (same hash a frozen version records)."""
    return service._hash(service.build_snapshot(session, _load(session, requirement_id)))


def snapshot(session: Session, requirement_id: UUID) -> dict[str, Any]:
    return service.build_snapshot(session, _load(session, requirement_id))


def version_snapshot(
    session: Session, requirement_id: UUID, version_id: UUID
) -> tuple[VersionSummary, dict[str, Any]]:
    from app.modules.requirements.models import RequirementVersion

    v = session.get(RequirementVersion, version_id)
    if v is None or v.requirement_id != requirement_id:
        raise NotFoundError("Version not found")
    return VersionSummary.model_validate(v, from_attributes=True), dict(v.snapshot)


def record_quality_report(
    session: Session,
    actor: Actor,
    requirement_id: UUID,
    *,
    overall: int,
    dimensions: list[dict[str, Any]],
    issues: list[dict[str, Any]],
    agent_run_id: UUID | None,
) -> None:
    service.record_quality_report(
        session,
        actor,
        _load(session, requirement_id),
        overall=overall,
        dimensions=dimensions,
        issues=issues,
        agent_run_id=agent_run_id,
    )


def latest_quality(session: Session, requirement_id: UUID) -> QualitySummary | None:
    reports = repository.quality_reports(session, requirement_id)
    return QualitySummary.model_validate(reports[0], from_attributes=True) if reports else None


def trace_links(session: Session, requirement_id: UUID) -> list[dict[str, Any]]:
    return [
        {
            "from_item_id": link.from_item_id,
            "target_kind": link.target_kind,
            "target_item_id": link.target_item_id,
            "target_ref": link.target_ref,
            "link_type": link.link_type,
        }
        for link in repository.trace_links(session, requirement_id)
    ]


def add_external_trace(
    session: Session, actor: Actor, requirement_id: UUID, item_id: UUID, external_key: str
) -> None:
    """Record ``item implements <external issue>`` (used by the Jira sync)."""
    from app.modules.requirements.models import TraceLink

    exists = session.scalar(
        select(func.count())
        .select_from(TraceLink)
        .where(
            TraceLink.from_item_id == item_id,
            TraceLink.target_kind == "external_issue",
            TraceLink.target_ref == external_key,
        )
    )
    if not exists:
        session.add(
            TraceLink(
                requirement_id=requirement_id,
                from_item_id=item_id,
                target_kind="external_issue",
                target_ref=external_key,
                link_type="implements",
                created_by=actor.id,
                updated_by=actor.id,
            )
        )
        session.flush()


def recompute_completeness(session: Session, requirement_id: UUID) -> int:
    return service.recompute_completeness(session, _load(session, requirement_id))


def item_by_id(session: Session, item_id: UUID) -> ItemSummary | None:
    item = session.get(RequirementItem, item_id)
    return ItemSummary.model_validate(item, from_attributes=True) if item else None


def validate_item_body(item_type: str, body: dict[str, Any]) -> dict[str, Any]:
    """Validate an item body for its type; raises pydantic.ValidationError when invalid."""
    from app.modules.requirements.schemas import validate_body

    return validate_body(item_type, body)


def create_requirement(
    session: Session,
    actor: Actor,
    project_id: UUID,
    *,
    title: str,
    description: str,
    requirement_type: str,
    intake_channel: str,
) -> RequirementSummary:
    """Create a requirement through the normal rules (permission, template, audit)."""
    from app.modules.requirements.schemas import RequirementCreate

    data = RequirementCreate.model_validate(
        {
            "title": title,
            "description": description,
            "requirement_type": requirement_type,
            "intake_channel": intake_channel,
        }
    )
    return _req(service.create(session, actor, project_id, data))
