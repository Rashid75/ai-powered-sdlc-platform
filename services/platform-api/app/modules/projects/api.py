from uuid import UUID

from fastapi import APIRouter, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, ValidationFailedError
from app.modules.identity import contracts as identity
from app.modules.identity.contracts import CurrentActor, Permission
from app.modules.projects import repository, service
from app.modules.projects.models import Project
from app.modules.projects.schemas import (
    DeletedProjectOut,
    ProjectCreate,
    ProjectDelete,
    ProjectOut,
    ProjectUpdate,
)
from app.shared.db.session import DbSession
from app.shared.pagination import Page, Paging

router = APIRouter(prefix="/projects", tags=["projects"])


class MemberIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    project_roles: list[str] = Field(min_length=1, max_length=10)


class MembersIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    members: list[MemberIn] = Field(min_length=1, max_length=50)


class MemberOut(BaseModel):
    user_id: UUID
    display_name: str
    email: str
    job_title: str | None
    project_roles: list[str]


def _out(session: Session, actor: identity.Actor, project: Project) -> ProjectOut:
    out = ProjectOut.model_validate(project)
    owner = identity.get_users(session, [project.owner_id]).get(project.owner_id)
    out.owner_name = owner.display_name if owner else None
    out.my_roles = sorted(identity.project_roles(session, actor, project.id))
    return out


@router.get("")
def list_projects(
    actor: CurrentActor, session: DbSession, paging: Paging, include_archived: bool = False
) -> Page[ProjectOut]:
    ids = identity.accessible_project_ids(session, actor)
    rows, total = repository.list_projects(
        session,
        ids=ids,
        include_archived=include_archived,
        limit=paging.limit,
        offset=paging.offset,
    )
    return Page(
        items=[_out(session, actor, p) for p in rows],
        total=total,
        limit=paging.limit,
        offset=paging.offset,
    )


@router.post("", status_code=status.HTTP_201_CREATED)
def create_project(data: ProjectCreate, actor: CurrentActor, session: DbSession) -> ProjectOut:
    return _out(session, actor, service.create(session, actor, data))


@router.get("/deleted")
def list_deleted_projects(actor: CurrentActor, session: DbSession) -> list[DeletedProjectOut]:
    """Administrators only: deleted projects that can be restored."""
    rows = service.list_deleted(session, actor)
    names = identity.get_users(session, [p.deleted_by for p in rows if p.deleted_by])
    return [
        DeletedProjectOut.model_validate(p).model_copy(
            update={
                "deleted_by_name": names[p.deleted_by].display_name
                if p.deleted_by in names
                else None
            }
        )
        for p in rows
    ]


@router.get("/{project_id}")
def get_project(project_id: UUID, actor: CurrentActor, session: DbSession) -> ProjectOut:
    return _out(session, actor, service.get_visible(session, actor, project_id))


@router.patch("/{project_id}")
def update_project(
    project_id: UUID, data: ProjectUpdate, actor: CurrentActor, session: DbSession
) -> ProjectOut:
    return _out(session, actor, service.update(session, actor, project_id, data))


@router.post("/{project_id}/delete")
def delete_project(
    project_id: UUID, data: ProjectDelete, actor: CurrentActor, session: DbSession
) -> ProjectOut:
    """Soft delete: hidden and closed to everyone, records kept; an administrator can restore it."""
    return _out(session, actor, service.delete(session, actor, project_id, data))


@router.post("/{project_id}/restore")
def restore_project(project_id: UUID, actor: CurrentActor, session: DbSession) -> ProjectOut:
    return _out(session, actor, service.restore(session, actor, project_id))


@router.post("/{project_id}/archive")
def archive_project(project_id: UUID, actor: CurrentActor, session: DbSession) -> ProjectOut:
    return _out(session, actor, service.archive(session, actor, project_id))


@router.get("/{project_id}/members")
def list_members(project_id: UUID, actor: CurrentActor, session: DbSession) -> list[MemberOut]:
    service.get_visible(session, actor, project_id)
    return [
        MemberOut(
            user_id=u.id,
            display_name=u.display_name,
            email=u.email,
            job_title=u.job_title,
            project_roles=roles,
        )
        for u, roles in identity.project_members(session, project_id)
    ]


@router.post("/{project_id}/members", status_code=status.HTTP_201_CREATED)
def add_members(
    project_id: UUID, data: MembersIn, actor: CurrentActor, session: DbSession
) -> list[MemberOut]:
    """Add several people, each with their own roles: all of them, or none. Someone who is already
    a member is refused, so their roles are never replaced by accident."""
    service.get_visible(session, actor, project_id)
    identity.require(session, actor, Permission.PROJECT_MANAGE, project_id)
    ids = [m.user_id for m in data.members]
    if len(set(ids)) != len(ids):
        raise ValidationFailedError("The same person is listed twice")
    for m in data.members:
        _validate_roles(m.project_roles)
    names = identity.get_users(session, ids)
    already = [
        names[i].display_name for i in ids if identity.is_project_member(session, i, project_id)
    ]
    if already:
        raise ConflictError(f"Already in this project: {', '.join(already)}")
    for m in data.members:
        identity.upsert_member(session, actor, project_id, m.user_id, m.project_roles)
    return list_members(project_id, actor, session)


@router.put("/{project_id}/members")
def upsert_member(
    project_id: UUID, data: MemberIn, actor: CurrentActor, session: DbSession
) -> list[MemberOut]:
    service.get_visible(session, actor, project_id)
    identity.require(session, actor, Permission.PROJECT_MANAGE, project_id)
    _validate_roles(data.project_roles)
    identity.upsert_member(session, actor, project_id, data.user_id, data.project_roles)
    return list_members(project_id, actor, session)


@router.delete("/{project_id}/members/{user_id}")
def remove_member(
    project_id: UUID, user_id: UUID, actor: CurrentActor, session: DbSession
) -> list[MemberOut]:
    service.get_visible(session, actor, project_id)
    identity.require(session, actor, Permission.PROJECT_MANAGE, project_id)
    identity.remove_member(session, actor, project_id, user_id)
    return list_members(project_id, actor, session)


def _validate_roles(roles: list[str]) -> None:
    valid = {r.value for r in identity.Role} - {"administrator"}
    unknown = sorted(set(roles) - valid)
    if unknown:
        raise ValidationFailedError(
            f"Unknown project roles: {', '.join(unknown)}", details={"valid": sorted(valid)}
        )
