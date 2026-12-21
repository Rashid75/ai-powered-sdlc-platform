"""Public interface of the identity module. Other modules call ONLY these."""

from collections.abc import Callable, Sequence
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.modules.identity import auth, repository, service
from app.modules.identity.permissions import PROJECT_ROLE_PERMISSIONS, Permission, Role
from app.shared.actor import Actor
from app.shared.db.session import DbSession

__all__ = ["Actor", "CurrentActor", "Permission", "Role", "UserSummary"]


class UserSummary(BaseModel):
    id: UUID
    display_name: str
    email: str
    job_title: str | None
    is_active: bool


def get_current_actor(
    request: Request, session: DbSession, settings: Annotated[Settings, Depends(get_settings)]
) -> Actor:
    headers = {k.lower(): v for k, v in request.headers.items()}
    return auth.authenticate(session, headers, settings)


CurrentActor = Annotated[Actor, Depends(get_current_actor)]


def require(
    session: Session, actor: Actor, permission: Permission, project_id: UUID | None = None
) -> None:
    """Raise ForbiddenError unless the actor holds the permission (in the project)."""
    service.require(session, actor, permission, project_id)


def has_permission(
    session: Session, actor: Actor, permission: Permission, project_id: UUID | None = None
) -> bool:
    return service.has_permission(session, actor, permission, project_id)


def set_project_gate(check: Callable[[Session, UUID], bool]) -> None:
    """Lets the projects module close a deleted project to every project permission."""
    service.set_project_gate(check)


def project_roles(session: Session, actor: Actor, project_id: UUID) -> frozenset[str]:
    return service.project_roles_of(session, actor, project_id)


def project_roles_with(permission: Permission) -> frozenset[str]:
    """The project roles that grant ``permission``."""
    return frozenset(
        r.value for r, perms in PROJECT_ROLE_PERMISSIONS.items() if permission in perms
    )


def user_project_roles(session: Session, user_id: UUID, project_id: UUID) -> frozenset[str]:
    membership = repository.get_membership(session, project_id, user_id)
    return frozenset(membership.project_roles) if membership else frozenset()


def accessible_project_ids(session: Session, actor: Actor) -> list[UUID] | None:
    """Project IDs the actor may view; ``None`` means all (administrator oversight)."""
    if "administrator" in actor.roles:
        return None
    return service.project_ids_for(session, actor)


def get_users(session: Session, ids: Sequence[UUID]) -> dict[UUID, UserSummary]:
    return {
        u.id: UserSummary(
            id=u.id,
            display_name=u.display_name,
            email=u.email,
            job_title=u.job_title,
            is_active=u.is_active,
        )
        for u in repository.users_by_ids(session, ids)
    }


def is_project_member(session: Session, user_id: UUID, project_id: UUID) -> bool:
    return repository.get_membership(session, project_id, user_id) is not None


def users_with_project_role(session: Session, project_id: UUID, role: str) -> list[UserSummary]:
    return [
        UserSummary(
            id=u.id,
            display_name=u.display_name,
            email=u.email,
            job_title=u.job_title,
            is_active=u.is_active,
        )
        for u in service.users_with_project_role(session, project_id, role)
    ]


def project_members(session: Session, project_id: UUID) -> list[tuple[UserSummary, list[str]]]:
    return [
        (
            UserSummary(
                id=u.id,
                display_name=u.display_name,
                email=u.email,
                job_title=u.job_title,
                is_active=u.is_active,
            ),
            list(m.project_roles),
        )
        for m, u in repository.members_of_project(session, project_id)
    ]


def upsert_member(
    session: Session, actor: Actor, project_id: UUID, user_id: UUID, roles: list[str]
) -> None:
    service.upsert_member(session, actor, project_id, user_id, roles)


def remove_member(session: Session, actor: Actor, project_id: UUID, user_id: UUID) -> None:
    service.remove_member(session, actor, project_id, user_id)


def administrator_ids(session: Session) -> list[UUID]:
    """Active platform administrators (e.g. to ask a second one to approve a change)."""
    users, _ = repository.list_users(session, query=None, active_only=True, limit=200, offset=0)
    return [u.id for u in users if Role.ADMINISTRATOR.value in u.global_roles]
