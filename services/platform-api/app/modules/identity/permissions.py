"""Roles and permissions (RBAC). Changes here are reviewed like any code change and audited
through version control.

Two levels:
- **Global roles** on the user (e.g. administrator, compliance_officer).
- **Project roles** on a project membership (e.g. business_analyst on project X).

A permission is granted when a global role grants it, or - for project-scoped permissions -
when the actor's roles *in that project* grant it.
"""

from enum import StrEnum


class Role(StrEnum):
    ADMINISTRATOR = "administrator"
    PROJECT_MANAGER = "project_manager"
    PRODUCT_OWNER = "product_owner"
    BUSINESS_ANALYST = "business_analyst"
    SOLUTION_ARCHITECT = "solution_architect"
    TECH_LEAD = "tech_lead"
    DEVELOPER = "developer"
    QA_ENGINEER = "qa_engineer"
    UX_DESIGNER = "ux_designer"
    SECURITY = "security"
    COMPLIANCE_OFFICER = "compliance_officer"
    OPERATIONS = "operations"
    DATA_OWNER = "data_owner"
    DEVOPS = "devops"
    STAKEHOLDER = "stakeholder"
    REVIEWER = "reviewer"
    APPROVER = "approver"


class Permission(StrEnum):
    # Global
    PLATFORM_ADMIN = "platform.admin"
    USER_MANAGE = "user.manage"
    TEMPLATE_MANAGE = "template.manage"
    AI_CONFIGURE = "ai.configure"
    AUDIT_VIEW = "audit.view"
    PROJECT_CREATE = "project.create"
    # Project-scoped
    PROJECT_VIEW = "project.view"
    PROJECT_MANAGE = "project.manage"
    REQUIREMENT_CREATE = "requirement.create"
    REQUIREMENT_EDIT = "requirement.edit"
    REQUIREMENT_CONFIRM = "requirement.confirm"
    REQUIREMENT_ANALYZE = "requirement.analyze"
    STAKEHOLDER_MANAGE = "stakeholder.manage"
    QUESTION_ANSWER = "question.answer"
    DECISION_RECORD = "decision.record"
    REVIEW_SUBMIT = "review.submit"
    REQUIREMENT_APPROVE = "requirement.approve"
    INTEGRATION_MANAGE = "integration.manage"
    INTEGRATION_SYNC = "integration.sync"
    PROJECT_AUDIT_VIEW = "project.audit_view"


GLOBAL_PERMISSIONS: frozenset[Permission] = frozenset(
    {
        Permission.PLATFORM_ADMIN,
        Permission.USER_MANAGE,
        Permission.TEMPLATE_MANAGE,
        Permission.AI_CONFIGURE,
        Permission.AUDIT_VIEW,
        Permission.PROJECT_CREATE,
    }
)

_EDITORS = {Role.PRODUCT_OWNER, Role.BUSINESS_ANALYST, Role.PROJECT_MANAGER}
_REVIEWERS = {
    Role.BUSINESS_ANALYST,
    Role.SOLUTION_ARCHITECT,
    Role.TECH_LEAD,
    Role.DEVELOPER,
    Role.QA_ENGINEER,
    Role.UX_DESIGNER,
    Role.SECURITY,
    Role.COMPLIANCE_OFFICER,
    Role.OPERATIONS,
    Role.DATA_OWNER,
    Role.DEVOPS,
    Role.REVIEWER,
    Role.PRODUCT_OWNER,
}

# Global role -> global permissions.
GLOBAL_ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.ADMINISTRATOR: frozenset(
        {
            Permission.PLATFORM_ADMIN,
            Permission.USER_MANAGE,
            Permission.TEMPLATE_MANAGE,
            Permission.AI_CONFIGURE,
            Permission.AUDIT_VIEW,
            Permission.PROJECT_CREATE,
        }
    ),
    Role.COMPLIANCE_OFFICER: frozenset({Permission.AUDIT_VIEW}),
    Role.PROJECT_MANAGER: frozenset({Permission.PROJECT_CREATE}),
    Role.PRODUCT_OWNER: frozenset({Permission.PROJECT_CREATE}),
}

# Project role -> project-scoped permissions. Every member can view the project.
PROJECT_ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    role: frozenset({Permission.PROJECT_VIEW, Permission.QUESTION_ANSWER}) for role in Role
}
for _role in _EDITORS:
    PROJECT_ROLE_PERMISSIONS[_role] |= {
        Permission.REQUIREMENT_CREATE,
        Permission.REQUIREMENT_EDIT,
        Permission.REQUIREMENT_CONFIRM,
        Permission.REQUIREMENT_ANALYZE,
        Permission.STAKEHOLDER_MANAGE,
        Permission.DECISION_RECORD,
        Permission.INTEGRATION_SYNC,
    }
for _role in _REVIEWERS:
    PROJECT_ROLE_PERMISSIONS[_role] |= {Permission.REVIEW_SUBMIT}
for _role in (
    Role.STAKEHOLDER,
    Role.OPERATIONS,
    Role.DATA_OWNER,
    Role.SECURITY,
    Role.COMPLIANCE_OFFICER,
    Role.SOLUTION_ARCHITECT,
    Role.TECH_LEAD,
    Role.QA_ENGINEER,
):
    PROJECT_ROLE_PERMISSIONS[_role] |= {Permission.REQUIREMENT_CONFIRM}
for _role in (Role.PROJECT_MANAGER, Role.PRODUCT_OWNER):
    PROJECT_ROLE_PERMISSIONS[_role] |= {
        Permission.PROJECT_MANAGE,
        Permission.INTEGRATION_MANAGE,
        Permission.PROJECT_AUDIT_VIEW,
    }
PROJECT_ROLE_PERMISSIONS[Role.COMPLIANCE_OFFICER] |= {Permission.PROJECT_AUDIT_VIEW}
# Approval is granted per template rule (the approver must hold the role the template names);
# REQUIREMENT_APPROVE marks roles that may ever sign off.
for _role in (
    Role.PRODUCT_OWNER,
    Role.COMPLIANCE_OFFICER,
    Role.SECURITY,
    Role.APPROVER,
    Role.SOLUTION_ARCHITECT,
    Role.BUSINESS_ANALYST,
    Role.OPERATIONS,
    Role.QA_ENGINEER,
):
    PROJECT_ROLE_PERMISSIONS[_role] |= {Permission.REQUIREMENT_APPROVE}


def global_permissions(roles: frozenset[str]) -> frozenset[Permission]:
    granted: set[Permission] = set()
    for role in roles:
        if role in Role.__members__.values():
            granted |= GLOBAL_ROLE_PERMISSIONS.get(Role(role), frozenset())
    return frozenset(granted)


def project_permissions(project_roles: frozenset[str]) -> frozenset[Permission]:
    granted: set[Permission] = set()
    for role in project_roles:
        if role in Role.__members__.values():
            granted |= PROJECT_ROLE_PERMISSIONS.get(Role(role), frozenset())
    return frozenset(granted)


def validate_roles(roles: list[str]) -> list[str]:
    valid = {r.value for r in Role}
    unknown = sorted(set(roles) - valid)
    if unknown:
        raise ValueError(f"unknown roles: {', '.join(unknown)}")
    return sorted(set(roles))
