"""Public interface of the requirements module."""

# ``validate_item_body(item_type, body)`` raises pydantic.ValidationError on invalid bodies.

import re
from collections.abc import Sequence
from datetime import date, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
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
    # For AI items, who started the run: they may not confirm it (maker-checker).
    created_by: UUID | None = None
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
    citations: list[dict[str, Any]] = []


class VersionSummary(BaseModel):
    id: UUID
    label: str
    status: str
    content_hash: str
    approved_at: datetime | None
    change_reason: str | None = None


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
    rows = session.scalars(
        select(Requirement).where(
            Requirement.id.in_(list(set(ids))), Requirement.deleted_at.is_(None)
        )
    ).all()
    return {r.id: _req(r) for r in rows}


def requirements_for_projects(
    session: Session, project_ids: Sequence[UUID] | None
) -> list[RequirementSummary]:
    stmt = select(Requirement).where(Requirement.deleted_at.is_(None))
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
            Requirement.project_id == req.project_id,
            Requirement.id != req.id,
            Requirement.deleted_at.is_(None),
        )
    ):
        overlap = len(mine & words(f"{other.title} {other.description}"))
        if overlap >= 2:
            scored.append((overlap, other.created_at, other))
    scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
    return [_req(r) for _, _, r in scored[:limit]]


# Items that describe behaviour worth checking a new requirement against.
_KNOWLEDGE_ITEMS = ("business_rule", "functional_requirement", "constraint", "nfr", "user_story")


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{4,}", text.lower()) if w not in _STOP_WORDS}


def _body_text(body: dict[str, Any]) -> str:
    return "; ".join(str(v) for v in body.values() if v)


def project_knowledge(
    session: Session,
    requirement_id: UUID,
    *,
    documents: Sequence[dict[str, Any]] = (),
    limit: int = 25,
) -> dict[str, Any]:
    """What the project already has, for checking a requirement against: passages from every other
    requirement in the SAME project (its summary and its business rules, functional requirements,
    constraints, NFRs and user stories), ranked by words in common with this requirement.

    `documents` are accepted statements from the project's uploaded documentation; those attached to
    another requirement are ranked with it, and project-level ("Current system") documentation is
    ranked as describing the current system. Approved requirements describe the current system; the
    others are still in progress. Rejected requirements and rejected items are left out.
    Deterministic, read-only, no model call: only the top `limit` passages are returned, never the
    whole project."""
    req = _load(session, requirement_id)
    own = repository.items(session, req.id, include_rejected=False)
    mine = _words(
        " ".join(
            [req.title, req.description, req.business_objective or ""]
            + [f"{i.title} {_body_text(i.body)}" for i in own]
        )
    )
    others = session.scalars(
        select(Requirement)
        .where(
            Requirement.project_id == req.project_id,
            Requirement.id != req.id,
            Requirement.status != "rejected",
            Requirement.deleted_at.is_(None),
        )
        .order_by(Requirement.number)
    ).all()
    items: dict[UUID, list[RequirementItem]] = {}
    if others:
        for item in session.scalars(
            select(RequirementItem).where(
                RequirementItem.requirement_id.in_([r.id for r in others]),
                RequirementItem.item_type.in_(_KNOWLEDGE_ITEMS),
                RequirementItem.confirmation_state != "rejected",
            )
        ):
            items.setdefault(item.requirement_id, []).append(item)
    # Only documents of requirements still in the project (not this one, rejected or deleted)
    # and the project's own documentation count.
    usable = {o.id for o in others} | {None}
    docs: dict[UUID | None, list[dict[str, Any]]] = {}
    for d in documents:
        if d["requirement_id"] in usable:
            docs.setdefault(d["requirement_id"], []).append(d)
    scored: list[tuple[int, int, dict[str, Any]]] = []
    for other in others:
        base = {
            "requirement_id": str(other.id),
            "requirement_key": other.key,
            "requirement_title": other.title,
            "status": "approved" if other.status == "approved" else "in_progress",
        }
        summary = f"{other.title}. {other.description}"
        if other.business_objective:
            summary += f" Objective: {other.business_objective}"
        passages = [{**base, "ref": other.key, "kind": "requirement", "text": summary[:1200]}]
        for item in sorted(items.get(other.id, []), key=lambda i: i.key):
            passages.append(
                {
                    **base,
                    "ref": f"{other.key}/{item.key}",
                    "kind": item.item_type,
                    "text": f"{item.title}: {_body_text(item.body)}"[:800],
                }
            )
        for d in docs.get(other.id, []):
            where = f" (p. {d['page']})" if d.get("page") else ""
            section = f"{d['section']}: " if d.get("section") else ""
            passages.append(
                {
                    **base,
                    "ref": f"{other.key}/{d['filename']}#{d['seq']}",
                    "kind": "document",
                    "source": f"{d['filename']}{where}",
                    "text": f"{section}{d['text']}"[:800],
                }
            )
        for p in passages:
            overlap = len(mine & _words(p["text"]))
            if overlap >= 2:
                # Approved behaviour is what the system does today: rank it first on a tie.
                scored.append((overlap, base["status"] == "approved", {**p, "relevance": overlap}))
    # Project-level documentation describes the current system, whatever requirement asks.
    for d in docs.get(None, []):
        where = f" (p. {d['page']})" if d.get("page") else ""
        section = f"{d['section']}: " if d.get("section") else ""
        doc_passage: dict[str, Any] = {
            "requirement_id": None,
            "requirement_key": None,
            "requirement_title": d["filename"],
            "status": "documentation",
            "document_id": str(d["document_id"]),
            "ref": f"DOC/{d['filename']}#{d['seq']}",
            "kind": "document",
            "source": f"{d['filename']}{where}",
            "text": f"{section}{d['text']}"[:800],
        }
        overlap = len(mine & _words(doc_passage["text"]))
        if overlap >= 2:
            scored.append((overlap, True, {**doc_passage, "relevance": overlap}))
    scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
    return {
        "requirements_checked": len(others),
        "documents_checked": len({d["document_id"] for ds in docs.values() for d in ds}),
        "passages": [p for _, _, p in scored[:limit]],
    }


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


def version_history(session: Session, requirement_id: UUID) -> list[VersionSummary]:
    """Every version of the requirement, newest first."""
    return [
        VersionSummary.model_validate(v, from_attributes=True)
        for v in repository.versions(session, requirement_id)
    ]


def compare_snapshots(
    older: dict[str, Any], newer: dict[str, Any]
) -> tuple[list[Any], list[Any], list[Any]]:
    """Items added, removed and changed (``{"key", "from", "to"}``) between two snapshots."""
    return service.compare(older, newer)


def quality_history(session: Session, requirement_id: UUID) -> list[QualitySummary]:
    """Every quality report of the requirement, newest first."""
    return [
        QualitySummary.model_validate(r, from_attributes=True)
        for r in repository.quality_reports(session, requirement_id)
    ]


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


def recompute_completeness(session: Session, requirement_id: UUID) -> int:
    return service.recompute_completeness(session, _load(session, requirement_id))


def item_by_id(session: Session, item_id: UUID) -> ItemSummary | None:
    item = session.get(RequirementItem, item_id)
    return ItemSummary.model_validate(item, from_attributes=True) if item else None


def validate_item_body(item_type: str, body: dict[str, Any]) -> dict[str, Any]:
    """Validate an item body for its type; raises pydantic.ValidationError when invalid."""
    from app.modules.requirements.schemas import validate_body

    return validate_body(item_type, body)
