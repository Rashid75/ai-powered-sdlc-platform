"""Public interface of the policies module."""

from uuid import UUID

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.modules.policies import repository
from app.modules.policies.models import Template
from app.modules.policies.schemas import AIAuthority, BankQuestion, Section

# Roles that take part in the business requirement phase. Kept short on purpose: other
# specialists (operations, UX, DevOps, ...) are involved in later phases.
PHASE_ROLES = (
    "product_owner",
    "business_analyst",
    "compliance_officer",
    "security",
    "solution_architect",
    "qa_engineer",
)


class TemplateSpec(BaseModel):
    id: UUID
    code: str
    version: int
    name: str
    requirement_type: str
    mandatory_sections: list[Section]
    mandatory_stakeholder_roles: list[str]
    approval_roles: list[str]
    question_bank: list[BankQuestion]
    min_quality_score: int
    ai_authority: AIAuthority


def _spec(t: Template) -> TemplateSpec:
    """Template rules as the workflow applies them. Requirements created before migration 0017
    stay on their older template version; its other roles (operations, UX, ...) are not part of
    this phase and can no longer be assigned, so they are left out rather than block the gate."""
    spec = TemplateSpec.model_validate(t, from_attributes=True)
    return spec.model_copy(
        update={
            "mandatory_stakeholder_roles": [
                r for r in spec.mandatory_stakeholder_roles if r in PHASE_ROLES
            ],
            "approval_roles": [r for r in spec.approval_roles if r in PHASE_ROLES],
        }
    )


def get_template(session: Session, template_id: UUID) -> TemplateSpec:
    template = repository.get(session, template_id)
    if template is None:
        raise NotFoundError("Template not found")
    return _spec(template)


def active_template_for_type(session: Session, requirement_type: str) -> TemplateSpec | None:
    template = repository.active_for_type(session, requirement_type)
    return _spec(template) if template else None
