from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.projects.models import Project


def get(session: Session, project_id: UUID) -> Project | None:
    return session.get(Project, project_id)


def get_by_key(session: Session, key: str) -> Project | None:
    return session.scalar(select(Project).where(Project.key == key))


def list_projects(
    session: Session,
    *,
    ids: Sequence[UUID] | None,
    include_archived: bool,
    limit: int,
    offset: int,
) -> tuple[Sequence[Project], int]:
    stmt = select(Project)
    if ids is not None:
        stmt = stmt.where(Project.id.in_(list(ids)))
    # Deleted projects never appear in lists; administrators see them via list_deleted.
    stmt = stmt.where(
        Project.status == "active" if not include_archived else Project.status != "deleted"
    )
    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = session.scalars(stmt.order_by(Project.name).limit(limit).offset(offset)).all()
    return rows, total


def is_open(session: Session, project_id: UUID) -> bool:
    """False only for a deleted project. A missing project is left to the caller's own check."""
    return session.scalar(select(Project.status).where(Project.id == project_id)) != "deleted"


def list_deleted(session: Session) -> Sequence[Project]:
    return session.scalars(
        select(Project).where(Project.status == "deleted").order_by(Project.deleted_at.desc())
    ).all()
