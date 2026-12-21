from collections.abc import Callable, Sequence
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.errors import ConflictError, ForbiddenError, NotFoundError
from app.modules.audit.contracts import diff, record_event
from app.modules.identity import repository
from app.modules.identity.models import ProjectMember, User
from app.modules.identity.permissions import (
    GLOBAL_PERMISSIONS,
    Permission,
    global_permissions,
    project_permissions,
)
from app.modules.identity.schemas import UserCreate, UserUpdate
from app.shared.actor import Actor

# ---------------------------------------------------------------- authorisation


# Set by the projects module: False for a deleted project, which then grants nothing to anyone.
# (Identity cannot import projects, so the check is handed in rather than looked up here.)
def _always_open(_session: Session, _project_id: UUID) -> bool:
    return True


_project_open: Callable[[Session, UUID], bool] = _always_open


def set_project_gate(check: Callable[[Session, UUID], bool]) -> None:
    global _project_open
    _project_open = check


def project_roles_of(session: Session, actor: Actor, project_id: UUID) -> frozenset[str]:
    membership = repository.get_membership(session, project_id, actor.id)
    return frozenset(membership.project_roles) if membership else frozenset()


def has_permission(
    session: Session, actor: Actor, permission: Permission, project_id: UUID | None = None
) -> bool:
    if permission in global_permissions(actor.roles):
        return True
    if permission in GLOBAL_PERMISSIONS or project_id is None:
        return False
    if not _project_open(session, project_id):
        return False
    # Administrators can see every project (oversight) but act in a project only as a member.
    if permission == Permission.PROJECT_VIEW and "administrator" in actor.roles:
        return True
    return permission in project_permissions(project_roles_of(session, actor, project_id))


def require(
    session: Session, actor: Actor, permission: Permission, project_id: UUID | None = None
) -> None:
    if not has_permission(session, actor, permission, project_id):
        raise ForbiddenError(f"Missing permission: {permission.value}")


# ---------------------------------------------------------------- users


def create_user(session: Session, actor: Actor, data: UserCreate) -> User:
    require(session, actor, Permission.USER_MANAGE)
    if repository.get_user_by_email(session, data.email):
        raise ConflictError("A user with this email already exists")
    user = User(
        email=data.email,
        display_name=data.display_name,
        job_title=data.job_title,
        global_roles=data.global_roles,
        created_by=actor.id,
        updated_by=actor.id,
    )
    session.add(user)
    session.flush()
    record_event(
        session,
        actor,
        action="user.created",
        entity_type="user",
        entity_id=user.id,
        summary=f"Created user {user.display_name}",
        changes={"email": user.email, "global_roles": user.global_roles},
    )
    return user


def update_user(session: Session, actor: Actor, user_id: UUID, data: UserUpdate) -> User:
    require(session, actor, Permission.USER_MANAGE)
    user = repository.get_user(session, user_id)
    if user is None:
        raise NotFoundError("User not found")
    if user.id == actor.id and data.is_active is False:
        raise ConflictError("You cannot deactivate your own account")
    if (
        user.id == actor.id
        and data.global_roles is not None
        and "administrator" in user.global_roles
        and "administrator" not in data.global_roles
    ):
        raise ConflictError("You cannot remove your own administrator role")
    before = {
        "display_name": user.display_name,
        "job_title": user.job_title,
        "global_roles": list(user.global_roles),
        "is_active": user.is_active,
    }
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(user, field, value)
    user.updated_by = actor.id
    session.flush()
    after = {
        "display_name": user.display_name,
        "job_title": user.job_title,
        "global_roles": list(user.global_roles),
        "is_active": user.is_active,
    }
    changes = diff(before, after)
    if changes:
        record_event(
            session,
            actor,
            action="user.updated",
            entity_type="user",
            entity_id=user.id,
            summary=f"Updated user {user.display_name}",
            changes=changes,
        )
    return user


def get_user(session: Session, user_id: UUID) -> User:
    user = repository.get_user(session, user_id)
    if user is None:
        raise NotFoundError("User not found")
    return user


# ---------------------------------------------------------------- membership


_MANAGING = {"project_manager", "product_owner"}


def _ensure_other_manager(session: Session, project_id: UUID, user_id: UUID) -> None:
    """Someone other than ``user_id`` must still be able to manage the project."""
    others = [
        m
        for m, _ in repository.members_of_project(session, project_id)
        if m.user_id != user_id and _MANAGING & set(m.project_roles)
    ]
    if not others:
        raise ConflictError("A project needs at least one project manager or product owner")


def upsert_member(
    session: Session, actor: Actor, project_id: UUID, user_id: UUID, roles: list[str]
) -> ProjectMember:
    """Caller (projects module) must have checked project.manage and that the project exists."""
    user = get_user(session, user_id)
    if not user.is_active:
        raise ConflictError("Cannot add a deactivated user")
    member = repository.get_membership(session, project_id, user_id)
    if member is None:
        member = ProjectMember(
            project_id=project_id,
            user_id=user_id,
            project_roles=roles,
            created_by=actor.id,
            updated_by=actor.id,
        )
        session.add(member)
        action, before = "project.member_added", []
    else:
        before = list(member.project_roles)
        if _MANAGING & set(before) and not _MANAGING & set(roles):
            _ensure_other_manager(session, project_id, user_id)
        member.project_roles = roles
        member.updated_by = actor.id
        action = "project.member_updated"
    session.flush()
    record_event(
        session,
        actor,
        action=action,
        entity_type="project",
        entity_id=project_id,
        project_id=project_id,
        summary=f"{user.display_name}: {', '.join(roles)}",
        changes={"user_id": str(user_id), "project_roles": {"from": before, "to": roles}},
    )
    return member


def remove_member(session: Session, actor: Actor, project_id: UUID, user_id: UUID) -> None:
    member = repository.get_membership(session, project_id, user_id)
    if member is None:
        raise NotFoundError("Member not found")
    user = get_user(session, user_id)
    _ensure_other_manager(session, project_id, user_id)
    session.delete(member)
    session.flush()
    record_event(
        session,
        actor,
        action="project.member_removed",
        entity_type="project",
        entity_id=project_id,
        project_id=project_id,
        summary=f"Removed {user.display_name}",
        changes={
            "user_id": str(user_id),
            "project_roles": {"from": member.project_roles, "to": []},
        },
    )


def project_ids_for(session: Session, actor: Actor) -> list[UUID]:
    return [m.project_id for m in repository.memberships_for_user(session, actor.id)]


def users_with_project_role(session: Session, project_id: UUID, role: str) -> Sequence[User]:
    return [
        u
        for m, u in repository.members_of_project(session, project_id)
        if role in m.project_roles and u.is_active
    ]
