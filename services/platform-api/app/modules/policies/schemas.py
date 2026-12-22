from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

RequirementType = Literal[
    "payment_workflow",
    "new_feature",
    "api_integration",
    "regulatory_change",
    "ui_enhancement",
    "bug_fix",
]
Code = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[a-z][a-z0-9_]{2,59}$")]
Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Long = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]

ROLE_VALUES = {
    "project_manager",
    "product_owner",
    "business_analyst",
    "solution_architect",
    "tech_lead",
    "developer",
    "qa_engineer",
    "ux_designer",
    "security",
    "compliance_officer",
    "operations",
    "data_owner",
    "devops",
    "stakeholder",
    "reviewer",
    "approver",
}


class AIAuthority(BaseModel):
    """What AI may do without a person (ADR-0006). Defaults follow the Requirement Phase deck."""

    model_config = ConfigDict(extra="forbid")

    suggest_stakeholders: bool = True
    draft_questions: bool = True
    generate_drafts: bool = True
    send_questions_without_review: bool = False
    auto_assign_reviewers: bool = False
    auto_stage_transition: bool = False


class Section(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{1,49}$")]
    title: Short
    description: Long | None = None


class BankQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{1,49}$")]
    text: Long
    section: str | None = None
    rationale: Long | None = None
    mandatory: bool = False
    suggested_role: str | None = None
    options: list[Short] = Field(default_factory=list, max_length=10)


def _check_roles(roles: list[str]) -> list[str]:
    unknown = sorted(set(roles) - ROLE_VALUES)
    if unknown:
        raise ValueError(f"unknown roles: {', '.join(unknown)}")
    return sorted(set(roles))


class TemplateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Short
    description: Long | None = None
    requirement_type: RequirementType
    mandatory_sections: list[Section] = Field(min_length=1, max_length=30)
    mandatory_stakeholder_roles: list[str] = Field(default_factory=list)
    approval_roles: list[str] = Field(min_length=1)
    question_bank: list[BankQuestion] = Field(default_factory=list, max_length=100)
    min_quality_score: int = Field(default=80, ge=0, le=100)
    ai_authority: AIAuthority = Field(default_factory=AIAuthority)

    _roles = field_validator("mandatory_stakeholder_roles", "approval_roles")(_check_roles)

    @field_validator("mandatory_sections")
    @classmethod
    def _unique_sections(cls, value: list[Section]) -> list[Section]:
        keys = [s.key for s in value]
        if len(keys) != len(set(keys)):
            raise ValueError("section keys must be unique")
        return value


class TemplateVersionIn(TemplateIn):
    """A new version says why it changed; the reason is kept in the audit trail."""

    change_note: str = Field(min_length=10, max_length=500)


class TemplateCreate(TemplateIn):
    code: Code


class TemplateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str
    version: int
    name: str
    description: str | None
    requirement_type: str
    is_active: bool
    mandatory_sections: list[Section]
    mandatory_stakeholder_roles: list[str]
    approval_roles: list[str]
    question_bank: list[BankQuestion]
    min_quality_score: int
    ai_authority: AIAuthority
    created_at: datetime
    created_by: UUID
