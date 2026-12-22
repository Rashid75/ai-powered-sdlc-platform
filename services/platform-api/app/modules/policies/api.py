from uuid import UUID

from fastapi import APIRouter, status

from app.modules.identity.contracts import CurrentActor
from app.modules.policies import repository, service
from app.modules.policies.schemas import TemplateCreate, TemplateOut, TemplateVersionIn
from app.shared.db.session import DbSession

router = APIRouter(prefix="/templates", tags=["templates"])


@router.get("")
def list_templates(actor: CurrentActor, session: DbSession) -> list[TemplateOut]:
    """Active template versions (visible to every signed-in user)."""
    return [TemplateOut.model_validate(t) for t in repository.list_active(session)]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_template(data: TemplateCreate, actor: CurrentActor, session: DbSession) -> TemplateOut:
    return TemplateOut.model_validate(service.create(session, actor, data))


@router.get("/{template_id}")
def get_template(template_id: UUID, actor: CurrentActor, session: DbSession) -> TemplateOut:
    return TemplateOut.model_validate(service.get(session, template_id))


@router.get("/{template_id}/versions")
def list_versions(template_id: UUID, actor: CurrentActor, session: DbSession) -> list[TemplateOut]:
    template = service.get(session, template_id)
    return [TemplateOut.model_validate(t) for t in repository.versions(session, template.code)]


@router.post("/{template_id}/versions", status_code=status.HTTP_201_CREATED)
def publish_version(
    template_id: UUID, data: TemplateVersionIn, actor: CurrentActor, session: DbSession
) -> TemplateOut:
    """Template managers only. The previous version is retired; requirements already started
    keep the version they began with."""
    return TemplateOut.model_validate(service.new_version(session, actor, template_id, data))


@router.post("/{template_id}/activate")
def activate(template_id: UUID, actor: CurrentActor, session: DbSession) -> TemplateOut:
    return TemplateOut.model_validate(service.set_active(session, actor, template_id, True))


@router.post("/{template_id}/deactivate")
def deactivate(template_id: UUID, actor: CurrentActor, session: DbSession) -> TemplateOut:
    return TemplateOut.model_validate(service.set_active(session, actor, template_id, False))
