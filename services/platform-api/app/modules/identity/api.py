from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.core.config import Settings, get_settings
from app.modules.identity import repository, service
from app.modules.identity.contracts import CurrentActor
from app.modules.identity.permissions import Permission, global_permissions, project_permissions
from app.modules.identity.schemas import (
    AuthConfigOut,
    DevUser,
    MembershipOut,
    MeOut,
    UserCreate,
    UserDirectoryEntry,
    UserOut,
    UserUpdate,
)
from app.modules.policies.contracts import PHASE_ROLES
from app.shared.db.session import DbSession
from app.shared.pagination import Page, Paging

router = APIRouter(tags=["identity"])


@router.get("/auth/config")
def auth_config(
    session: DbSession, settings: Annotated[Settings, Depends(get_settings)]
) -> AuthConfigOut:
    """Public: tells the frontend how to sign in. Dev users are listed only in local mode."""
    if settings.auth_mode == "local":
        users, _ = repository.list_users(session, query=None, active_only=True, limit=200, offset=0)
        # Offer only the people the business requirement phase needs (its six roles), project
        # managers (on the platform or in a project) and administrators; specialists for later
        # phases stay in the database but are not listed.
        listed = {*PHASE_ROLES, "project_manager"}
        users = [
            u
            for u in users
            if {"administrator", "project_manager"} & set(u.global_roles)
            or any(
                set(m.project_roles) & listed
                for m in repository.memberships_for_user(session, u.id)
            )
        ]
        return AuthConfigOut(
            mode="local",
            dev_users=[
                DevUser(
                    email=u.email,
                    display_name=u.display_name,
                    job_title=u.job_title,
                    global_roles=list(u.global_roles),
                )
                for u in users
            ],
        )
    return AuthConfigOut(
        mode="oidc", oidc_issuer=settings.oidc_issuer, oidc_audience=settings.oidc_audience
    )


@router.get("/me")
def me(actor: CurrentActor, session: DbSession) -> MeOut:
    user = service.get_user(session, actor.id)
    memberships = repository.memberships_for_user(session, actor.id)
    perms = set(global_permissions(actor.roles))
    return MeOut(
        user=UserOut.model_validate(user),
        permissions=sorted(p.value for p in perms),
        memberships=[
            MembershipOut(project_id=m.project_id, project_roles=list(m.project_roles))
            for m in memberships
        ],
        mfa_verified=actor.mfa_verified,
        auth_method=actor.auth_method,
    )


@router.get("/me/projects/{project_id}/permissions")
def my_project_permissions(project_id: UUID, actor: CurrentActor, session: DbSession) -> list[str]:
    roles = service.project_roles_of(session, actor, project_id)
    perms = set(global_permissions(actor.roles)) | set(project_permissions(roles))
    if "administrator" in actor.roles:
        perms.add(Permission.PROJECT_VIEW)
    return sorted(p.value for p in perms)


@router.get("/users/directory")
def user_directory(
    actor: CurrentActor,
    session: DbSession,
    paging: Paging,
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> Page[UserDirectoryEntry]:
    users, total = repository.list_users(
        session, query=q, active_only=True, limit=paging.limit, offset=paging.offset
    )
    return Page(
        items=[UserDirectoryEntry.model_validate(u) for u in users],
        total=total,
        limit=paging.limit,
        offset=paging.offset,
    )


@router.get("/users")
def list_users(
    actor: CurrentActor,
    session: DbSession,
    paging: Paging,
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> Page[UserOut]:
    service.require(session, actor, Permission.USER_MANAGE)
    users, total = repository.list_users(
        session, query=q, active_only=False, limit=paging.limit, offset=paging.offset
    )
    return Page(
        items=[UserOut.model_validate(u) for u in users],
        total=total,
        limit=paging.limit,
        offset=paging.offset,
    )


@router.post("/users", status_code=status.HTTP_201_CREATED)
def create_user(data: UserCreate, actor: CurrentActor, session: DbSession) -> UserOut:
    return UserOut.model_validate(service.create_user(session, actor, data))


@router.patch("/users/{user_id}")
def update_user(
    user_id: UUID, data: UserUpdate, actor: CurrentActor, session: DbSession
) -> UserOut:
    return UserOut.model_validate(service.update_user(session, actor, user_id, data))
