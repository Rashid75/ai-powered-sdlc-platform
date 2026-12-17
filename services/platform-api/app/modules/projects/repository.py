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
    if not include_archived:
        stmt = stmt.where(Project.status == "active")
    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = session.scalars(stmt.order_by(Project.name).limit(limit).offset(offset)).all()
    return rows, total
