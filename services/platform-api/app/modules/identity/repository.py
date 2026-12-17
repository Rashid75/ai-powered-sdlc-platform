from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.modules.identity.models import ProjectMember, User


def get_user(session: Session, user_id: UUID) -> User | None:
    return session.get(User, user_id)


def get_user_by_email(session: Session, email: str) -> User | None:
    return session.scalar(select(User).where(func.lower(User.email) == email.lower()))


def get_user_by_subject(session: Session, issuer: str, subject: str) -> User | None:
    return session.scalar(
        select(User).where(User.external_issuer == issuer, User.external_subject == subject)
    )


def list_users(
    session: Session, *, query: str | None, active_only: bool, limit: int, offset: int
) -> tuple[Sequence[User], int]:
    stmt = select(User)
    if query:
        like = f"%{query.lower()}%"
        stmt = stmt.where(
            or_(func.lower(User.email).like(like), func.lower(User.display_name).like(like))
        )
    if active_only:
        stmt = stmt.where(User.is_active.is_(True))
    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = session.scalars(stmt.order_by(User.display_name).limit(limit).offset(offset)).all()
    return rows, total


def users_by_ids(session: Session, ids: Sequence[UUID]) -> Sequence[User]:
    if not ids:
        return []
    return session.scalars(select(User).where(User.id.in_(list(set(ids))))).all()


def get_membership(session: Session, project_id: UUID, user_id: UUID) -> ProjectMember | None:
    return session.scalar(
        select(ProjectMember).where(
            ProjectMember.project_id == project_id, ProjectMember.user_id == user_id
        )
    )


def memberships_for_user(session: Session, user_id: UUID) -> Sequence[ProjectMember]:
    return session.scalars(select(ProjectMember).where(ProjectMember.user_id == user_id)).all()


def members_of_project(session: Session, project_id: UUID) -> Sequence[tuple[ProjectMember, User]]:
    rows = session.execute(
        select(ProjectMember, User)
        .join(User, User.id == ProjectMember.user_id)
        .where(ProjectMember.project_id == project_id)
        .order_by(User.display_name)
    ).all()
    return [(m, u) for m, u in rows]
