from uuid import UUID

from fastapi import APIRouter, status
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.modules.identity import contracts as identity
from app.modules.identity.contracts import CurrentActor, Permission
from app.modules.integrations import service
from app.modules.integrations.models import JiraConnection, SyncJob
from app.modules.integrations.schemas import (
    ConnectionIn,
    ConnectionOut,
    ImportIn,
    JobItemOut,
    JobOut,
    LinkOut,
)
from app.modules.projects import contracts as projects
from app.modules.requirements import contracts as requirements
from app.shared import secrets
from app.shared.db.session import DbSession

router = APIRouter(tags=["integrations"])


def _conn_out(c: JiraConnection) -> ConnectionOut:
    out = ConnectionOut.model_validate(c)
    out.secret_configured = c.mode == "simulated" or secrets.is_configured(c.secret_ref)
    return out


def _job_out(session: Session, job: SyncJob) -> JobOut:
    out = JobOut.model_validate(job)
    out.items = [JobItemOut.model_validate(i) for i in service.job_items(session, job.id)]
    return out


@router.get("/projects/{project_id}/integrations/jira")
def get_connection(project_id: UUID, actor: CurrentActor, session: DbSession) -> ConnectionOut:
    projects.get_visible_project(session, actor, project_id)
    identity.require(session, actor, Permission.INTEGRATION_MANAGE, project_id)
    conn = service.connection(session, project_id)
    if conn is None:
        raise NotFoundError("Jira is not connected for this project")
    return _conn_out(conn)


@router.put("/projects/{project_id}/integrations/jira")
def save_connection(
    project_id: UUID, data: ConnectionIn, actor: CurrentActor, session: DbSession
) -> ConnectionOut:
    return _conn_out(service.save_connection(session, actor, project_id, data.model_dump()))


@router.post("/projects/{project_id}/integrations/jira/import")
def import_issues(
    project_id: UUID, data: ImportIn, actor: CurrentActor, session: DbSession
) -> dict[str, list[str]]:
    return service.import_issues(
        session, actor, project_id, [i.model_dump() for i in data.issues], data.keys
    )


@router.post("/requirements/{requirement_id}/jira-sync", status_code=status.HTTP_201_CREATED)
def sync(requirement_id: UUID, actor: CurrentActor, session: DbSession) -> JobOut:
    return _job_out(session, service.sync(session, actor, requirement_id))


@router.get("/requirements/{requirement_id}/jira-sync")
def jobs(requirement_id: UUID, actor: CurrentActor, session: DbSession) -> list[JobOut]:
    requirements.get_requirement(session, actor, requirement_id)
    return [_job_out(session, j) for j in service.jobs_for(session, requirement_id)]


@router.get("/requirements/{requirement_id}/external-links")
def links(requirement_id: UUID, actor: CurrentActor, session: DbSession) -> list[LinkOut]:
    requirements.get_requirement(session, actor, requirement_id)
    return [LinkOut.model_validate(link) for link in service.links_for(session, requirement_id)]
