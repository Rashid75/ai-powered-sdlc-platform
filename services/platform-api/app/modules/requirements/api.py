from collections.abc import Callable
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, status
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.modules.identity import contracts as identity
from app.modules.identity.contracts import CurrentActor
from app.modules.projects import contracts as projects
from app.modules.requirements import repository, service
from app.modules.requirements.export import to_markdown
from app.modules.requirements.models import Requirement, RequirementItem
from app.modules.requirements.schemas import (
    ConfirmIn,
    DeletedRequirementOut,
    FindingCreate,
    FindingOut,
    FindingUpdate,
    ItemCreate,
    ItemOut,
    ItemUpdate,
    QualityReportOut,
    RejectIn,
    RequirementCreate,
    RequirementDelete,
    RequirementListOut,
    RequirementOut,
    RequirementUpdate,
    SourceIn,
    SourceOut,
    StartChangeIn,
    TraceLinkIn,
    TraceLinkOut,
    TraceRow,
    VersionDetailOut,
    VersionDiff,
    VersionOut,
)
from app.shared.db.session import DbSession
from app.shared.pagination import Paging

router = APIRouter(tags=["requirements"])

# Other modules contribute per-requirement counters (e.g. open questions from the stakeholders
# module) through this hook, so this module never imports them (no import cycle).
Counter = Callable[[Session, list[UUID]], dict[UUID, int]]
_counters: dict[str, Counter] = {}


def register_counter(name: str, fn: Counter) -> None:
    _counters[name] = fn


def _open_questions(session: Session, ids: list[UUID]) -> dict[UUID, int]:
    counter = _counters.get("open_questions")
    return counter(session, ids) if counter else {}


def _out(session: Session, reqs: list[Requirement]) -> list[RequirementOut]:
    ids = [r.id for r in reqs]
    owners = identity.get_users(session, [r.owner_id for r in reqs])
    counts = repository.item_counts(session, ids)
    questions = _open_questions(session, ids)
    out = []
    for r in reqs:
        o = RequirementOut.model_validate(r)
        owner = owners.get(r.owner_id)
        o.owner_name = owner.display_name if owner else None
        o.item_counts = counts.get(r.id, {})
        o.open_questions = questions.get(r.id, 0)
        out.append(o)
    return out


def _items_out(session: Session, items: list[RequirementItem]) -> list[ItemOut]:
    sources = repository.sources_for(session, [i.id for i in items])
    users = identity.get_users(session, [i.confirmed_by for i in items if i.confirmed_by])
    out = []
    for i in items:
        o = ItemOut.model_validate(i)
        o.sources = [SourceOut.model_validate(s) for s in sources.get(i.id, [])]
        if i.confirmed_by and i.confirmed_by in users:
            o.confirmed_by_name = users[i.confirmed_by].display_name
        out.append(o)
    return out


# ---------------------------------------------------------------- requirements


@router.get("/projects/{project_id}/requirements")
def list_requirements(
    project_id: UUID,
    actor: CurrentActor,
    session: DbSession,
    paging: Paging,
    stage: str | None = None,
    status_: Annotated[str | None, Query(alias="status")] = None,
    requirement_type: str | None = None,
    owner_id: UUID | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> RequirementListOut:
    projects.get_visible_project(session, actor, project_id)
    rows, total, counts = repository.list_for_project(
        session,
        project_id,
        stage=stage,
        status=status_,
        requirement_type=requirement_type,
        owner_id=owner_id,
        q=q,
        limit=paging.limit,
        offset=paging.offset,
    )
    return RequirementListOut(
        items=_out(session, list(rows)),
        total=total,
        limit=paging.limit,
        offset=paging.offset,
        status_counts=counts,
    )


@router.post("/projects/{project_id}/requirements", status_code=status.HTTP_201_CREATED)
def create_requirement(
    project_id: UUID, data: RequirementCreate, actor: CurrentActor, session: DbSession
) -> RequirementOut:
    return _out(session, [service.create(session, actor, project_id, data)])[0]


@router.get("/requirements/{requirement_id}")
def get_requirement(
    requirement_id: UUID, actor: CurrentActor, session: DbSession
) -> RequirementOut:
    return _out(session, [service.get_for(session, actor, requirement_id)])[0]


@router.post("/requirements/{requirement_id}/delete", status_code=status.HTTP_204_NO_CONTENT)
def delete_requirement(
    requirement_id: UUID, data: RequirementDelete, actor: CurrentActor, session: DbSession
) -> None:
    """Project managers only; approved, locked and in-review requirements cannot be deleted."""
    service.delete(session, actor, requirement_id, data)


@router.get("/projects/{project_id}/requirements/deleted")
def list_deleted_requirements(
    project_id: UUID, actor: CurrentActor, session: DbSession
) -> list[DeletedRequirementOut]:
    rows = service.list_deleted(session, actor, project_id)
    names = identity.get_users(session, [r.deleted_by for r in rows if r.deleted_by])
    return [
        DeletedRequirementOut.model_validate(r).model_copy(
            update={"deleted_by_name": names[r.deleted_by].display_name}
        )
        if r.deleted_by in names
        else DeletedRequirementOut.model_validate(r)
        for r in rows
    ]


@router.post("/requirements/{requirement_id}/restore")
def restore_requirement(
    requirement_id: UUID, actor: CurrentActor, session: DbSession
) -> RequirementOut:
    return _out(session, [service.restore(session, actor, requirement_id)])[0]


@router.patch("/requirements/{requirement_id}")
def update_requirement(
    requirement_id: UUID, data: RequirementUpdate, actor: CurrentActor, session: DbSession
) -> RequirementOut:
    return _out(session, [service.update(session, actor, requirement_id, data)])[0]


# ---------------------------------------------------------------- items


@router.get("/requirements/{requirement_id}/items")
def list_items(
    requirement_id: UUID,
    actor: CurrentActor,
    session: DbSession,
    item_type: str | None = None,
    include_rejected: bool = True,
) -> list[ItemOut]:
    req = service.get_for(session, actor, requirement_id)
    return _items_out(session, list(repository.items(session, req.id, item_type, include_rejected)))


@router.post("/requirements/{requirement_id}/items", status_code=status.HTTP_201_CREATED)
def create_item(
    requirement_id: UUID, data: ItemCreate, actor: CurrentActor, session: DbSession
) -> ItemOut:
    return _items_out(session, [service.add_item(session, actor, requirement_id, data)])[0]


@router.patch("/requirements/{requirement_id}/items/{item_id}")
def update_item(
    requirement_id: UUID, item_id: UUID, data: ItemUpdate, actor: CurrentActor, session: DbSession
) -> ItemOut:
    return _items_out(
        session, [service.update_item(session, actor, requirement_id, item_id, data)]
    )[0]


@router.post("/requirements/{requirement_id}/items/confirm")
def confirm_items(
    requirement_id: UUID, data: ConfirmIn, actor: CurrentActor, session: DbSession
) -> list[ItemOut]:
    items = service.confirm_items(session, actor, requirement_id, data.item_ids, data.note)
    return _items_out(session, items)


@router.post("/requirements/{requirement_id}/items/reject")
def reject_items(
    requirement_id: UUID, data: RejectIn, actor: CurrentActor, session: DbSession
) -> list[ItemOut]:
    return _items_out(
        session, service.reject_items(session, actor, requirement_id, data.item_ids, data.reason)
    )


@router.post(
    "/requirements/{requirement_id}/items/{item_id}/sources", status_code=status.HTTP_201_CREATED
)
def add_source(
    requirement_id: UUID, item_id: UUID, data: SourceIn, actor: CurrentActor, session: DbSession
) -> SourceOut:
    return SourceOut.model_validate(
        service.add_source(session, actor, requirement_id, item_id, data)
    )


# ---------------------------------------------------------------- findings


@router.get("/requirements/{requirement_id}/findings")
def list_findings(
    requirement_id: UUID, actor: CurrentActor, session: DbSession
) -> list[FindingOut]:
    req = service.get_for(session, actor, requirement_id)
    return [FindingOut.model_validate(f) for f in repository.findings(session, req.id)]


@router.post("/requirements/{requirement_id}/findings", status_code=status.HTTP_201_CREATED)
def create_finding(
    requirement_id: UUID, data: FindingCreate, actor: CurrentActor, session: DbSession
) -> FindingOut:
    req = service.get_for(session, actor, requirement_id)
    service.require_perm(session, actor, req, identity.Permission.REQUIREMENT_EDIT)
    created = service.add_findings(
        session, actor, req, [data.model_dump()], origin="manual", agent_run_id=None
    )
    return FindingOut.model_validate(created[0])


@router.patch("/requirements/{requirement_id}/findings/{finding_id}")
def update_finding(
    requirement_id: UUID,
    finding_id: UUID,
    data: FindingUpdate,
    actor: CurrentActor,
    session: DbSession,
) -> FindingOut:
    return FindingOut.model_validate(
        service.update_finding(
            session, actor, requirement_id, finding_id, data.status, data.resolution_note
        )
    )


# ---------------------------------------------------------------- versions


@router.get("/requirements/{requirement_id}/versions")
def list_versions(
    requirement_id: UUID, actor: CurrentActor, session: DbSession
) -> list[VersionOut]:
    req = service.get_for(session, actor, requirement_id)
    return [VersionOut.model_validate(v) for v in repository.versions(session, req.id)]


@router.get("/requirements/{requirement_id}/versions/compare")
def compare_versions(
    requirement_id: UUID, from_label: str, to_label: str, actor: CurrentActor, session: DbSession
) -> VersionDiff:
    req = service.get_for(session, actor, requirement_id)
    a = repository.version_by_label(session, req.id, from_label)
    b = repository.version_by_label(session, req.id, to_label)
    if a is None or b is None:
        raise NotFoundError("Version not found")
    snap_b = (
        b.snapshot
        if b.status in ("approved", "superseded")
        else service.build_snapshot(session, req)
    )
    added, removed, changed = service.compare(a.snapshot, snap_b)
    return VersionDiff(
        from_label=from_label, to_label=to_label, added=added, removed=removed, changed=changed
    )


@router.get("/requirements/{requirement_id}/versions/{version_id}")
def get_version(
    requirement_id: UUID, version_id: UUID, actor: CurrentActor, session: DbSession
) -> VersionDetailOut:
    req = service.get_for(session, actor, requirement_id)
    version = next((v for v in repository.versions(session, req.id) if v.id == version_id), None)
    if version is None:
        raise NotFoundError("Version not found")
    return VersionDetailOut.model_validate(version)


@router.post("/requirements/{requirement_id}/changes", status_code=status.HTTP_201_CREATED)
def start_change(
    requirement_id: UUID, data: StartChangeIn, actor: CurrentActor, session: DbSession
) -> VersionOut:
    return VersionOut.model_validate(
        service.start_change(session, actor, requirement_id, data.reason)
    )


@router.get("/requirements/{requirement_id}/export", response_model=None)
def export(
    requirement_id: UUID,
    actor: CurrentActor,
    session: DbSession,
    format_: Annotated[Literal["json", "markdown"], Query(alias="format")] = "json",
    version_id: UUID | None = None,
) -> dict[str, object] | PlainTextResponse:
    req = service.get_for(session, actor, requirement_id)
    if version_id:
        version = next(
            (v for v in repository.versions(session, req.id) if v.id == version_id), None
        )
        if version is None:
            raise NotFoundError("Version not found")
        snap, label, vstatus = version.snapshot, version.label, version.status
    else:
        snap, label, vstatus = (
            service.build_snapshot(session, req),
            req.current_version_label,
            "working copy",
        )
    if format_ == "markdown":
        return PlainTextResponse(to_markdown(snap, label, vstatus), media_type="text/markdown")
    return {"format": "ai-sdlc.requirement-spec/v1", "version": label, "status": vstatus, **snap}


# ---------------------------------------------------------------- trace links & quality


@router.get("/requirements/{requirement_id}/trace-links")
def list_trace_links(
    requirement_id: UUID, actor: CurrentActor, session: DbSession
) -> list[TraceLinkOut]:
    req = service.get_for(session, actor, requirement_id)
    return [TraceLinkOut.model_validate(t) for t in repository.trace_links(session, req.id)]


@router.post("/requirements/{requirement_id}/trace-links", status_code=status.HTTP_201_CREATED)
def add_trace_link(
    requirement_id: UUID, data: TraceLinkIn, actor: CurrentActor, session: DbSession
) -> TraceLinkOut:
    return TraceLinkOut.model_validate(service.add_trace_link(session, actor, requirement_id, data))


@router.delete(
    "/requirements/{requirement_id}/trace-links/{link_id}", status_code=status.HTTP_204_NO_CONTENT
)
def delete_trace_link(
    requirement_id: UUID, link_id: UUID, actor: CurrentActor, session: DbSession
) -> None:
    service.delete_trace_link(session, actor, requirement_id, link_id)


@router.get("/requirements/{requirement_id}/traceability")
def traceability(requirement_id: UUID, actor: CurrentActor, session: DbSession) -> list[TraceRow]:
    """REQ -> story -> acceptance criterion -> tests / external issues, with coverage gaps."""
    req = service.get_for(session, actor, requirement_id)
    items = [i for i in repository.items(session, req.id) if i.confirmation_state != "rejected"]
    links = repository.trace_links(session, req.id)
    tests: dict[UUID, list[str]] = {}
    issues: dict[UUID, list[str]] = {}
    for link in links:
        if link.target_kind == "test_case" and link.target_ref:
            tests.setdefault(link.from_item_id, []).append(link.target_ref)
        if link.target_kind == "external_issue" and link.target_ref:
            issues.setdefault(link.from_item_id, []).append(link.target_ref)
    rows: list[TraceRow] = []
    for story in [i for i in items if i.item_type == "user_story"]:
        criteria = [i for i in items if i.parent_id == story.id]
        if not criteria:
            rows.append(
                TraceRow(
                    requirement_key=req.key,
                    story_key=story.key,
                    story_title=story.title,
                    criterion_key=None,
                    criterion_title=None,
                    tests=[],
                    external_issues=issues.get(story.id, []),
                    gap="Story has no acceptance criteria",
                )
            )
        for ac in criteria:
            ac_tests = tests.get(ac.id, [])
            rows.append(
                TraceRow(
                    requirement_key=req.key,
                    story_key=story.key,
                    story_title=story.title,
                    criterion_key=ac.key,
                    criterion_title=ac.title,
                    tests=ac_tests,
                    external_issues=issues.get(story.id, []) + issues.get(ac.id, []),
                    gap=None if ac_tests else "No test linked",
                )
            )
    return rows


@router.get("/requirements/{requirement_id}/quality")
def quality_reports(
    requirement_id: UUID, actor: CurrentActor, session: DbSession
) -> list[QualityReportOut]:
    req = service.get_for(session, actor, requirement_id)
    return [QualityReportOut.model_validate(r) for r in repository.quality_reports(session, req.id)]
