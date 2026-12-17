"""policies: seed the six standard requirement templates (Phase 2.5)

The data is written out here (not imported from app code) so this migration stays the same
even if the app's defaults change later. Admins publish new versions through the API; this
migration only creates version 1 of each template when that code does not exist yet.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-16
"""

import json
from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SYSTEM = "00000000-0000-0000-0000-000000000000"

AI_DEFAULT = {
    "suggest_stakeholders": True,
    "draft_questions": True,
    "generate_drafts": True,
    "send_questions_without_review": False,
    "auto_assign_reviewers": False,
    "auto_stage_transition": False,
}


def s(key: str, title: str, description: str) -> dict[str, str]:
    return {"key": key, "title": title, "description": description}


def q(
    key: str,
    text: str,
    section: str,
    role: str,
    *,
    mandatory: bool = True,
    rationale: str | None = None,
    options: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "key": key,
        "text": text,
        "section": section,
        "suggested_role": role,
        "mandatory": mandatory,
        "rationale": rationale,
        "options": options or [],
    }


COMMON = [
    s("business_objective", "Business objective", "Why this is needed and the measurable outcome."),
    s("scope", "Scope", "What is in and out of scope."),
    s("user_roles", "User roles", "Who uses the capability and with which permissions."),
]

TEMPLATES: list[dict[str, Any]] = [
    {
        "code": "payment_workflow",
        "name": "Payment / payroll workflow",
        "requirement_type": "payment_workflow",
        "description": "Money movement: payments, payroll, beneficiaries, bulk transfers.",
        "sections": [
            *COMMON,
            s(
                "approval_flow",
                "Approval / maker-checker",
                "Who initiates, who approves, segregation of duties.",
            ),
            s("limits", "Limits", "Per-transaction, daily and per-role limits; currency handling."),
            s(
                "audit_compliance",
                "Audit & compliance",
                "Audit trail, regulatory reporting, retention.",
            ),
            s(
                "failure_handling",
                "Failure handling",
                "Partial failure, retries, reversals, notifications.",
            ),
            s("security", "Security", "Authentication strength, MFA, fraud controls."),
        ],
        "stakeholders": [
            "product_owner",
            "business_analyst",
            "solution_architect",
            "qa_engineer",
            "security",
            "compliance_officer",
            "operations",
        ],
        "approval": ["product_owner", "compliance_officer", "security"],
        "min_score": 85,
        "questions": [
            q(
                "approval_threshold",
                "Above which amount does a payment need a second approver (maker-checker)?",
                "approval_flow",
                "product_owner",
                rationale="Segregation of duties is a SAMA CSF expectation.",
            ),
            q(
                "self_approval",
                "May the initiator also approve their own payment?",
                "approval_flow",
                "compliance_officer",
                options=["Never", "Below a threshold", "Yes"],
            ),
            q(
                "limits_def",
                "What are the per-transaction and daily limits, per role and per currency?",
                "limits",
                "product_owner",
            ),
            q(
                "partial_failure",
                "What happens when some payments in a batch fail?",
                "failure_handling",
                "solution_architect",
            ),
            q(
                "audit_fields",
                "Which events and fields must the audit trail capture, and for how long?",
                "audit_compliance",
                "compliance_officer",
            ),
            q("mfa_step_up", "Which actions require step-up MFA?", "security", "security"),
            q(
                "cutoff",
                "How are cut-off times and holidays handled?",
                "failure_handling",
                "operations",
                mandatory=False,
            ),
        ],
    },
    {
        "code": "new_feature",
        "name": "New feature",
        "requirement_type": "new_feature",
        "description": "A new user-facing capability.",
        "sections": [
            *COMMON,
            s("user_journeys", "User journeys", "Main flows and alternatives."),
            s("business_rules", "Business rules", "Rules the feature must enforce."),
            s(
                "nfrs",
                "Non-functional requirements",
                "Performance, availability, usability targets.",
            ),
        ],
        "stakeholders": [
            "product_owner",
            "business_analyst",
            "solution_architect",
            "qa_engineer",
            "ux_designer",
        ],
        "approval": ["product_owner", "solution_architect"],
        "min_score": 80,
        "questions": [
            q(
                "primary_users",
                "Who are the primary users and what problem does this solve for them?",
                "business_objective",
                "product_owner",
            ),
            q(
                "success_metric",
                "How will we measure success after release?",
                "business_objective",
                "product_owner",
            ),
            q(
                "out_of_scope",
                "What is explicitly out of scope for the first release?",
                "scope",
                "business_analyst",
            ),
            q(
                "permissions",
                "Which roles may use the feature, and with what permissions?",
                "user_roles",
                "security",
            ),
            q(
                "ux_states",
                "What empty, error and loading states are needed?",
                "user_journeys",
                "ux_designer",
                mandatory=False,
            ),
        ],
    },
    {
        "code": "api_integration",
        "name": "API integration",
        "requirement_type": "api_integration",
        "description": "Integration with an internal or external system through an API.",
        "sections": [
            *COMMON,
            s("interface_contract", "Interface contract", "Endpoints, payloads, versioning."),
            s("data_mapping", "Data mapping", "Field mapping and data classification."),
            s("security", "Security", "Authentication, authorisation, secrets, transport."),
            s("failure_handling", "Failure handling", "Timeouts, retries, idempotency, fallbacks."),
            s("nfrs", "Non-functional requirements", "Throughput, latency, availability."),
        ],
        "stakeholders": [
            "product_owner",
            "business_analyst",
            "solution_architect",
            "tech_lead",
            "qa_engineer",
            "security",
            "devops",
        ],
        "approval": ["product_owner", "solution_architect", "security"],
        "min_score": 80,
        "questions": [
            q(
                "counterparty",
                "Which system or partner is on the other side, and who owns it?",
                "interface_contract",
                "solution_architect",
            ),
            q(
                "auth_method",
                "How do the systems authenticate (mTLS, OAuth client credentials, ...)?",
                "security",
                "security",
            ),
            q(
                "data_classes",
                "Which data classes are exchanged, and does any leave the country?",
                "data_mapping",
                "compliance_officer",
                rationale="PDPL cross-border transfer rules.",
            ),
            q("idempotency", "How are retries made idempotent?", "failure_handling", "tech_lead"),
            q(
                "sla",
                "What latency and availability does the counterparty guarantee?",
                "nfrs",
                "devops",
            ),
        ],
    },
    {
        "code": "regulatory_change",
        "name": "Regulatory change",
        "requirement_type": "regulatory_change",
        "description": "A change required by a regulator, law or internal policy.",
        "sections": [
            *COMMON,
            s("regulation", "Regulation reference", "Regulation, article, deadline and regulator."),
            s("impact", "Impact assessment", "Affected products, processes, data and customers."),
            s("controls", "Controls", "Controls to implement and how they are evidenced."),
            s("audit_compliance", "Audit & compliance", "Reporting, evidence and retention."),
        ],
        "stakeholders": [
            "product_owner",
            "business_analyst",
            "compliance_officer",
            "security",
            "operations",
            "data_owner",
        ],
        "approval": ["compliance_officer", "product_owner", "security"],
        "min_score": 90,
        "questions": [
            q(
                "reg_reference",
                "Which regulation and article require this change, and what is the deadline?",
                "regulation",
                "compliance_officer",
            ),
            q(
                "jurisdictions",
                "Which jurisdictions are in scope?",
                "regulation",
                "compliance_officer",
                options=["KSA", "UAE", "Bahrain", "All"],
            ),
            q(
                "evidence",
                "What evidence will the regulator or auditor expect?",
                "controls",
                "compliance_officer",
            ),
            q(
                "customer_impact",
                "Are customers affected, and do they need to be notified?",
                "impact",
                "product_owner",
            ),
        ],
    },
    {
        "code": "ui_enhancement",
        "name": "UI enhancement",
        "requirement_type": "ui_enhancement",
        "description": "Changes to screens, text or usability with no new business logic.",
        "sections": [
            s("business_objective", "Business objective", "Why the change is needed."),
            s("screens", "Screens affected", "Which screens and states change."),
            s("accessibility", "Accessibility", "Contrast, keyboard, screen reader, RTL/Arabic."),
        ],
        "stakeholders": ["product_owner", "business_analyst", "qa_engineer", "ux_designer"],
        "approval": ["product_owner"],
        "min_score": 75,
        "questions": [
            q("screens_list", "Which screens and states are affected?", "screens", "ux_designer"),
            q(
                "rtl",
                "Does the change need Arabic / right-to-left support?",
                "accessibility",
                "ux_designer",
            ),
            q(
                "copy_owner",
                "Who approves the final wording?",
                "screens",
                "product_owner",
                mandatory=False,
            ),
        ],
    },
    {
        "code": "bug_fix",
        "name": "Bug fix",
        "requirement_type": "bug_fix",
        "description": "Correcting behaviour that does not match an approved requirement.",
        "sections": [
            s(
                "current_behaviour",
                "Current behaviour",
                "What happens now, with steps to reproduce.",
            ),
            s(
                "expected_behaviour",
                "Expected behaviour",
                "What should happen, with the source of truth.",
            ),
            s("impact", "Impact", "Who is affected and how severely."),
        ],
        "stakeholders": ["product_owner", "qa_engineer", "tech_lead"],
        "approval": ["product_owner"],
        "min_score": 70,
        "questions": [
            q(
                "repro",
                "What are the exact steps to reproduce?",
                "current_behaviour",
                "qa_engineer",
            ),
            q(
                "source_of_truth",
                "Which approved requirement defines the expected behaviour?",
                "expected_behaviour",
                "product_owner",
            ),
            q(
                "data_fix",
                "Is a data correction needed for records already affected?",
                "impact",
                "tech_lead",
            ),
        ],
    },
]


def upgrade() -> None:
    conn = op.get_bind()
    insert = sa.text(
        """
        INSERT INTO policies.templates
            (code, version, name, description, requirement_type, is_active, mandatory_sections,
             mandatory_stakeholder_roles, approval_roles, question_bank, min_quality_score,
             ai_authority, created_by, updated_by)
        SELECT CAST(:code AS varchar), 1, :name, :description, :requirement_type, true,
               CAST(:sections AS jsonb), CAST(:stakeholders AS varchar(40)[]),
               CAST(:approval AS varchar(40)[]), CAST(:questions AS jsonb), :min_score,
               CAST(:ai AS jsonb), CAST(:system AS uuid), CAST(:system AS uuid)
        WHERE NOT EXISTS (SELECT 1 FROM policies.templates WHERE code = CAST(:code AS varchar))
        """
    )
    for t in TEMPLATES:
        conn.execute(
            insert,
            {
                "code": t["code"],
                "name": t["name"],
                "description": t["description"],
                "requirement_type": t["requirement_type"],
                "sections": json.dumps(t["sections"]),
                "stakeholders": "{" + ",".join(t["stakeholders"]) + "}",
                "approval": "{" + ",".join(t["approval"]) + "}",
                "questions": json.dumps(t["questions"]),
                "min_score": t["min_score"],
                "ai": json.dumps(AI_DEFAULT),
                "system": SYSTEM,
            },
        )


def downgrade() -> None:
    codes = [t["code"] for t in TEMPLATES]
    op.get_bind().execute(
        sa.text("DELETE FROM policies.templates WHERE code = ANY(:codes) AND version = 1"),
        {"codes": codes},
    )
