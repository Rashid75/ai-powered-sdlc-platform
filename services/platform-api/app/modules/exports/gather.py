"""Collects everything an export shows, as plain data the file writers share."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.modules.exports.schemas import SectionKey
from app.modules.identity import contracts as identity
from app.modules.projects.contracts import ProjectSummary
from app.modules.requirements import contracts as requirements
from app.modules.requirements.contracts import RequirementSummary, VersionSummary
from app.modules.stakeholders import contracts as stakeholders
from app.modules.workflows import contracts as workflows

MARKS = {
    "approved": "APPROVED BASELINE",
    "superseded": "SUPERSEDED BASELINE",
    "in_approval": "DRAFT, AWAITING SIGN-OFF",
}


@dataclass
class ExportedRequirement:
    summary: RequirementSummary
    owner: str
    version: VersionSummary
    mark: str
    # The requirement, items and trace links as they are in the exported version.
    snapshot: dict[str, Any]
    # Unconfirmed AI suggestions left out of the export (0 when they were asked for).
    omitted_suggestions: int
    answers: list[dict[str, Any]] = field(default_factory=list)
    decisions: list[dict[str, Any]] = field(default_factory=list)
    approvals: list[dict[str, Any]] = field(default_factory=list)
    quality: dict[str, Any] | None = None
    open_points: list[dict[str, Any]] = field(default_factory=list)
    changes: dict[str, Any] | None = None

    @property
    def key(self) -> str:
        return self.summary.key

    @property
    def title(self) -> str:
        return str(self.snapshot["requirement"]["title"])

    @property
    def items(self) -> list[dict[str, Any]]:
        return list(self.snapshot.get("items", []))

    @property
    def label(self) -> str:
        return f"v{self.version.label}"

    @property
    def is_baseline(self) -> bool:
        return self.version.approved_at is not None

    def of_type(self, item_type: str) -> list[dict[str, Any]]:
        return [i for i in self.items if i["type"] == item_type]

    def criteria_of(self, story_key: str) -> list[dict[str, Any]]:
        return [i for i in self.of_type("acceptance_criterion") if i.get("parent") == story_key]

    def loose_criteria(self) -> list[dict[str, Any]]:
        """Criteria without an exported story (their story is an unconfirmed suggestion)."""
        stories = {s["key"] for s in self.of_type("user_story")}
        return [i for i in self.of_type("acceptance_criterion") if i.get("parent") not in stories]


@dataclass
class Package:
    project: ProjectSummary
    requirements: list[ExportedRequirement]
    sections: frozenset[str]
    exported_by: str
    exported_at: datetime

    @property
    def single(self) -> ExportedRequirement | None:
        return self.requirements[0] if len(self.requirements) == 1 else None

    @property
    def classification(self) -> str:
        return self.project.data_classification.upper()

    @property
    def mark(self) -> str:
        marks = {r.mark for r in self.requirements}
        return marks.pop() if len(marks) == 1 else "CONTAINS DRAFTS"


def _pick_version(
    req: RequirementSummary, versions: Sequence[VersionSummary], wanted: str
) -> VersionSummary:
    if wanted == "current":
        found = next((v for v in versions if v.label == req.current_version_label), None)
    elif wanted == "baseline":
        found = next((v for v in versions if v.status == "approved"), None)
    else:
        found = next((v for v in versions if v.label == wanted), None)
    if found is None:
        missing = "an approved baseline" if wanted == "baseline" else f"version {wanted}"
        raise NotFoundError(f"{req.key} does not have {missing}")
    return found


def _without_suggestions(snapshot: dict[str, Any]) -> tuple[dict[str, Any], int]:
    items = snapshot.get("items", [])
    omitted = {i["key"] for i in items if i.get("state") == "ai_suggestion"}
    return {
        **snapshot,
        "items": [i for i in items if i["key"] not in omitted],
        "trace_links": [
            link
            for link in snapshot.get("trace_links", [])
            if link["from"] not in omitted and link["to"] not in omitted
        ],
    }, len(omitted)


def _changes(
    session: Session,
    req: RequirementSummary,
    previous: VersionSummary | None,
    version: VersionSummary,
    snapshot: dict[str, Any],
    include_suggestions: bool,
) -> dict[str, Any]:
    if previous is None:
        return {"since": None, "reason": version.change_reason}
    _, older = requirements.version_snapshot(session, req.id, previous.id)
    if not include_suggestions:
        older, _ = _without_suggestions(older)
    added, removed, changed = requirements.compare_snapshots(older, snapshot)
    before, after = older["requirement"], snapshot["requirement"]
    fields = ("title", "description", "business_objective", "priority", "target_release")
    return {
        "since": previous.label,
        "reason": version.change_reason,
        "details": [f for f in fields if before.get(f) != after.get(f)],
        "added": [{"key": i["key"], "title": i["title"]} for i in added],
        "removed": [{"key": i["key"], "title": i["title"]} for i in removed],
        "changed": [
            {"key": c["key"], "from": c["from"]["title"], "to": c["to"]["title"]} for c in changed
        ],
    }


def gather(
    session: Session,
    req: RequirementSummary,
    *,
    wanted: str,
    sections: frozenset[SectionKey],
    include_suggestions: bool,
) -> ExportedRequirement:
    versions = requirements.version_history(session, req.id)
    version = _pick_version(req, versions, wanted)
    is_current = version.label == req.current_version_label
    if version.approved_at is None and is_current:
        snapshot = requirements.snapshot(session, req.id)
    else:
        _, snapshot = requirements.version_snapshot(session, req.id, version.id)
    omitted = 0
    if not include_suggestions:
        snapshot, omitted = _without_suggestions(snapshot)

    # A baseline shows what was true when it was approved, not what happened since. The labels
    # cannot tell: the first approval renames v0.x to v1.0, so the approval times decide.
    until = version.approved_at
    older = versions[versions.index(version) + 1 :]
    previous = next((v for v in older if v.approved_at is not None), None)
    since = previous.approved_at if previous else None

    def in_time(at: datetime | None) -> bool:
        return until is None or (at is not None and at <= until)

    answers = (
        [a for a in stakeholders.answer_records(session, req.id) if in_time(a.confirmed_at)]
        if "answers" in sections
        else []
    )
    decisions = (
        [d for d in stakeholders.decision_records(session, req.id) if in_time(d.decided_at)]
        if "decisions" in sections
        else []
    )
    reviews = (
        [
            r
            for r in workflows.review_records(session, req.id)
            if in_time(r.created_at) and (since is None or r.created_at > since)
        ]
        if "approvals" in sections
        else []
    )
    people = identity.get_users(
        session,
        [
            req.owner_id,
            *(u for a in answers for u in (a.answered_by, a.confirmed_by) if u),
            *(d.decided_by for d in decisions),
            *(r.reviewer_id for r in reviews),
        ],
    )

    def name(user_id: UUID | None) -> str:
        user = people.get(user_id) if user_id else None
        return user.display_name if user else "Unknown"

    out = ExportedRequirement(
        summary=req,
        owner=name(req.owner_id),
        version=version,
        mark="REJECTED DRAFT"
        if version.approved_at is None and req.status == "rejected"
        else MARKS.get(version.status, "DRAFT"),
        snapshot=snapshot,
        omitted_suggestions=omitted,
        answers=[
            {
                "key": a.key,
                "section": a.section,
                "question": a.question,
                "answer": a.answer,
                "answered_by": name(a.answered_by),
                "confirmed_by": name(a.confirmed_by),
                "confirmed_at": a.confirmed_at,
            }
            for a in answers
        ],
        decisions=[
            {
                "key": d.key,
                "title": d.title,
                "decision": d.decision,
                "rationale": d.rationale,
                "conflict": d.conflict,
                "decided_by": name(d.decided_by),
                "decided_at": d.decided_at,
            }
            for d in decisions
        ],
        approvals=[
            {
                "kind": "Sign-off" if r.kind == "signoff" else "Review",
                "role": r.role,
                "person": name(r.reviewer_id),
                "decision": r.decision,
                "comment": r.comment,
                "mfa_verified": r.mfa_verified,
                "decided_at": r.decided_at,
            }
            for r in reviews
        ],
    )
    if "quality" in sections:
        report = next(
            (q for q in requirements.quality_history(session, req.id) if in_time(q.created_at)),
            None,
        )
        if report:
            out.quality = {
                "score": report.overall_score,
                "version": report.version_label,
                "checked_at": report.created_at,
                "dimensions": report.dimensions,
                "issues": report.issues,
            }
        # Findings keep only their latest state, so they describe the current version alone.
        if is_current:
            out.open_points = [
                {
                    "kind": f.kind,
                    "title": f.title or f.text,
                    "text": f.text,
                    "severity": f.severity,
                }
                for f in requirements.list_findings(session, req.id, open_only=True)
            ]
    if "changes" in sections:
        out.changes = _changes(session, req, previous, version, snapshot, include_suggestions)
    return out
