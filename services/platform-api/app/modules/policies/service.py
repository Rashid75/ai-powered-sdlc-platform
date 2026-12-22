from uuid import UUID

from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.modules.audit.contracts import record_event
from app.modules.identity import contracts as identity
from app.modules.identity.contracts import Permission
from app.modules.policies import repository
from app.modules.policies.models import Template
from app.modules.policies.schemas import TemplateCreate, TemplateIn, TemplateVersionIn
from app.shared.actor import Actor


def get(session: Session, template_id: UUID) -> Template:
    template = repository.get(session, template_id)
    if template is None:
        raise NotFoundError("Template not found")
    return template


def _apply(template: Template, data: TemplateIn) -> None:
    template.name = data.name
    template.description = data.description
    template.requirement_type = data.requirement_type
    template.mandatory_sections = [s.model_dump() for s in data.mandatory_sections]
    template.mandatory_stakeholder_roles = data.mandatory_stakeholder_roles
    template.approval_roles = data.approval_roles
    template.question_bank = [q.model_dump() for q in data.question_bank]
    template.min_quality_score = data.min_quality_score
    template.ai_authority = data.ai_authority.model_dump()


def create(session: Session, actor: Actor, data: TemplateCreate) -> Template:
    identity.require(session, actor, Permission.TEMPLATE_MANAGE)
    if repository.max_version(session, data.code):
        raise ConflictError(f"Template code {data.code} already exists; add a new version instead")
    template = Template(
        code=data.code, version=1, is_active=True, created_by=actor.id, updated_by=actor.id
    )
    _apply(template, data)
    session.add(template)
    session.flush()
    record_event(
        session,
        actor,
        action="template.created",
        entity_type="template",
        entity_id=template.id,
        summary=f"Created template {template.name} v1",
        changes={
            "code": template.code,
            "approval_roles": template.approval_roles,
            "ai_authority": template.ai_authority,
        },
    )
    return template


def new_version(
    session: Session, actor: Actor, template_id: UUID, data: TemplateVersionIn
) -> Template:
    """Publish a new version; the previous active version is deactivated. Existing requirements
    keep their version (no silent policy change for work already in flight)."""
    identity.require(session, actor, Permission.TEMPLATE_MANAGE)
    previous = get(session, template_id)
    for old in repository.versions(session, previous.code):
        old.is_active = False
        old.updated_by = actor.id
    template = Template(
        code=previous.code,
        version=repository.max_version(session, previous.code) + 1,
        is_active=True,
        created_by=actor.id,
        updated_by=actor.id,
    )
    _apply(template, data)
    session.add(template)
    session.flush()
    record_event(
        session,
        actor,
        action="template.version_published",
        entity_type="template",
        entity_id=template.id,
        summary=f"Published {template.name} v{template.version}",
        changes={
            "mandatory_stakeholder_roles": {
                "from": previous.mandatory_stakeholder_roles,
                "to": template.mandatory_stakeholder_roles,
            },
            "approval_roles": {"from": previous.approval_roles, "to": template.approval_roles},
            "min_quality_score": {
                "from": previous.min_quality_score,
                "to": template.min_quality_score,
            },
            "ai_authority": {"from": previous.ai_authority, "to": template.ai_authority},
        },
        metadata={"change_note": data.change_note.strip(), "previous_version": previous.version},
    )
    return template


def set_active(session: Session, actor: Actor, template_id: UUID, active: bool) -> Template:
    identity.require(session, actor, Permission.TEMPLATE_MANAGE)
    template = get(session, template_id)
    if active:
        for other in repository.versions(session, template.code):
            other.is_active = False
    template.is_active = active
    template.updated_by = actor.id
    session.flush()
    record_event(
        session,
        actor,
        action="template.activated" if active else "template.deactivated",
        entity_type="template",
        entity_id=template.id,
        summary=f"{'Activated' if active else 'Deactivated'} {template.name} v{template.version}",
    )
    return template
