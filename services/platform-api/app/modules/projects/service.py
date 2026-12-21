from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.errors import ConflictError, ForbiddenError, NotFoundError
from app.modules.audit.contracts import diff, record_event
from app.modules.identity import contracts as identity
from app.modules.identity.contracts import Permission
from app.modules.projects import repository
from app.modules.projects.models import Project
from app.modules.projects.schemas import ProjectCreate, ProjectDelete, ProjectUpdate
from app.shared.actor import Actor

# A deleted project grants no project permission to anyone, so every module (requirements,
# questions, AI runs, documents) refuses it through the normal permission check.
identity.set_project_gate(repository.is_open)


def get_visible(session: Session, actor: Actor, project_id: UUID) -> Project:
    project = repository.get(session, project_id)
    # Same error whether missing or not visible: do not reveal that a project exists.
    if project is None or not identity.has_permission(
        session, actor, Permission.PROJECT_VIEW, project_id
    ):
        raise NotFoundError("Project not found")
    return project


def create(session: Session, actor: Actor, data: ProjectCreate) -> Project:
    identity.require(session, actor, Permission.PROJECT_CREATE)
    if repository.get_by_key(session, data.key):
        raise ConflictError(f"Project key {data.key} is already used")
    project = Project(
        key=data.key,
        name=data.name,
        description=data.description,
        data_classification=data.data_classification,
        owner_id=actor.id,
        created_by=actor.id,
        updated_by=actor.id,
    )
    session.add(project)
    session.flush()
    record_event(
        session,
        actor,
        action="project.created",
        entity_type="project",
        entity_id=project.id,
        project_id=project.id,
        summary=f"Created project {project.key} - {project.name}",
        changes={
            "key": project.key,
            "name": project.name,
            "data_classification": project.data_classification,
        },
    )
    # The creator manages the project until they hand it over.
    identity.upsert_member(session, actor, project.id, actor.id, ["project_manager"])
    return project


def update(session: Session, actor: Actor, project_id: UUID, data: ProjectUpdate) -> Project:
    project = get_visible(session, actor, project_id)
    identity.require(session, actor, Permission.PROJECT_MANAGE, project_id)
    if project.status == "archived":
        raise ConflictError("Archived projects cannot be changed")
    fields = ("name", "description", "data_classification", "owner_id")
    before = {f: str(getattr(project, f)) for f in fields}
    changes_in = data.model_dump(exclude_unset=True)
    if "owner_id" in changes_in and not identity.is_project_member(
        session, changes_in["owner_id"], project_id
    ):
        raise ConflictError("The new owner must be a project member")
    for field, value in changes_in.items():
        setattr(project, field, value)
    project.updated_by = actor.id
    session.flush()
    changes = diff(before, {f: str(getattr(project, f)) for f in fields})
    if changes:
        record_event(
            session,
            actor,
            action="project.updated",
            entity_type="project",
            entity_id=project.id,
            project_id=project.id,
            summary=f"Updated project {project.key}",
            changes=changes,
        )
    return project


def archive(session: Session, actor: Actor, project_id: UUID) -> Project:
    project = get_visible(session, actor, project_id)
    identity.require(session, actor, Permission.PROJECT_MANAGE, project_id)
    if project.status == "archived":
        return project
    project.status, project.archived_at, project.updated_by = (
        "archived",
        datetime.now(UTC),
        actor.id,
    )
    session.flush()
    record_event(
        session,
        actor,
        action="project.archived",
        entity_type="project",
        entity_id=project.id,
        project_id=project.id,
        summary=f"Archived project {project.key}",
    )
    return project


def delete(session: Session, actor: Actor, project_id: UUID, data: ProjectDelete) -> Project:
    """Soft delete by a project manager or product owner: the project and everything in it is
    hidden and closed to everyone, records are kept, and an administrator can restore it."""
    project = get_visible(session, actor, project_id)
    identity.require(session, actor, Permission.PROJECT_MANAGE, project_id)
    if data.confirm_key != project.key:
        raise ConflictError(f"Type the project key {project.key} to confirm")
    previous = project.status
    project.status, project.deleted_at, project.deleted_by = "deleted", datetime.now(UTC), actor.id
    project.delete_reason, project.updated_by = data.reason, actor.id
    session.flush()
    record_event(
        session,
        actor,
        action="project.deleted",
        entity_type="project",
        entity_id=project.id,
        project_id=project.id,
        summary=f"Deleted project {project.key}",
        changes={"status": {"from": previous, "to": "deleted"}},
        metadata={"reason": data.reason},
    )
    return project


def _require_admin(session: Session, actor: Actor) -> None:
    if not identity.has_permission(session, actor, Permission.PLATFORM_ADMIN):
        raise ForbiddenError("Only an administrator can see or restore deleted projects")


def list_deleted(session: Session, actor: Actor) -> list[Project]:
    _require_admin(session, actor)
    return list(repository.list_deleted(session))


def restore(session: Session, actor: Actor, project_id: UUID) -> Project:
    """An administrator brings a deleted project back exactly as it was (as active)."""
    _require_admin(session, actor)
    project = repository.get(session, project_id)
    if project is None or project.status != "deleted":
        raise NotFoundError("Deleted project not found")
    project.status, project.updated_by = "active", actor.id
    project.deleted_at = project.deleted_by = project.delete_reason = None
    session.flush()
    record_event(
        session,
        actor,
        action="project.restored",
        entity_type="project",
        entity_id=project.id,
        project_id=project.id,
        summary=f"Restored project {project.key}",
        changes={"status": {"from": "deleted", "to": "active"}},
    )
    return project
