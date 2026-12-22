"""Public interface of the projects module."""

from uuid import UUID

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.errors import ConflictError
from app.modules.projects import repository, service
from app.shared.actor import Actor


class ProjectSummary(BaseModel):
    id: UUID
    key: str
    name: str
    status: str
    data_classification: str
    owner_id: UUID
    description: str | None = None


def _summary(p: object) -> ProjectSummary:
    return ProjectSummary.model_validate(p, from_attributes=True)


def get_visible_project(session: Session, actor: Actor, project_id: UUID) -> ProjectSummary:
    """The project if the actor may see it; NotFoundError otherwise."""
    return _summary(service.get_visible(session, actor, project_id))


def get_project(session: Session, project_id: UUID) -> ProjectSummary | None:
    project = repository.get(session, project_id)
    return _summary(project) if project else None


def get_projects(session: Session, ids: list[UUID]) -> dict[UUID, ProjectSummary]:
    rows, _ = repository.list_projects(
        session, ids=ids, include_archived=True, limit=1000, offset=0
    )
    return {p.id: _summary(p) for p in rows}


def ensure_active(session: Session, actor: Actor, project_id: UUID) -> ProjectSummary:
    project = get_visible_project(session, actor, project_id)
    if project.status != "active":
        raise ConflictError("The project is archived")
    return project
