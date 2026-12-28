from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, ValidationFailedError
from app.modules.audit.contracts import record_event
from app.modules.exports import excel, markdown, pdf, structured, word
from app.modules.exports.gather import Package, gather
from app.modules.exports.schemas import ExportIn
from app.modules.identity import contracts as identity
from app.modules.projects import contracts as projects
from app.modules.requirements import contracts as requirements
from app.shared.actor import Actor

WRITERS = {
    "docx": (
        word.write,
        "docx",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ),
    "xlsx": (
        excel.write,
        "xlsx",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ),
    "pdf": (pdf.write, "pdf", "application/pdf"),
    "markdown": (markdown.write, "md", "text/markdown; charset=utf-8"),
    "json": (structured.write, "json", "application/json"),
}


def _filename(package: Package, extension: str) -> str:
    one = package.single
    if one:
        state = "baseline" if one.is_baseline else "draft"
        name = f"{package.project.key}-{one.key}-{one.label}-{state}"
    else:
        name = f"{package.project.key}-requirements-{package.exported_at:%Y-%m-%d}"
    return f"{name}.{extension}"


def export(
    session: Session, actor: Actor, project_id: UUID, data: ExportIn
) -> tuple[bytes, str, str]:
    """The file, its name and its media type. Every export is recorded in the audit trail."""
    project = projects.get_visible_project(session, actor, project_id)
    ids = list(dict.fromkeys(data.requirement_ids))
    if len(ids) > 1 and data.version not in ("current", "baseline"):
        raise ValidationFailedError("A version number can be chosen for a single requirement only")
    found = requirements.requirements_by_ids(session, ids)
    if any(i not in found or found[i].project_id != project.id for i in ids):
        raise NotFoundError("Requirement not found")
    sections = frozenset(data.sections)
    chosen = sorted((found[i] for i in ids), key=lambda r: r.key)
    actor_name = identity.get_users(session, [actor.id]).get(actor.id)
    package = Package(
        project=project,
        requirements=[
            gather(
                session,
                req,
                wanted=data.version,
                sections=sections,
                include_suggestions=data.include_ai_suggestions,
            )
            for req in chosen
        ],
        sections=frozenset(sections),
        exported_by=actor_name.display_name if actor_name else "Unknown",
        exported_at=datetime.now(UTC),
    )
    write, extension, media_type = WRITERS[data.format]
    content = write(package)
    one = package.single
    what = f"{one.key} {one.label}" if one else f"{len(package.requirements)} requirements"
    record_event(
        session,
        actor,
        action="requirement.exported",
        entity_type="requirement" if one else "project",
        entity_id=one.summary.id if one else project.id,
        project_id=project.id,
        summary=f"{what} exported as {extension} ({package.mark.lower()})",
        metadata={
            "format": data.format,
            "requirements": [f"{r.key} {r.label}" for r in package.requirements],
            "sections": sorted(sections),
            "include_ai_suggestions": data.include_ai_suggestions,
        },
    )
    return content, _filename(package, extension), media_type
