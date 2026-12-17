"""templates v+1: keep stakeholder roles to what the business requirement phase needs

Each active template gets a new version with shorter stakeholder and approval role lists; the old
version is deactivated, not changed, so requirements created from it keep their rules (audit).
Question-bank entries that pointed at a role no longer suggested go to the business analyst.

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-16 14:00:00
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0017"
down_revision: str | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SYSTEM = "00000000-0000-0000-0000-000000000000"
PHASE_ROLES = {
    "product_owner",
    "business_analyst",
    "compliance_officer",
    "security",
    "solution_architect",
    "qa_engineer",
}
ROLES: dict[str, tuple[list[str], list[str]]] = {
    # code: (mandatory stakeholder roles, approval roles)
    "payment_workflow": (
        ["product_owner", "business_analyst", "compliance_officer", "security"],
        ["product_owner", "compliance_officer", "security"],
    ),
    "regulatory_change": (
        ["product_owner", "business_analyst", "compliance_officer", "security"],
        ["product_owner", "compliance_officer", "security"],
    ),
    "api_integration": (
        ["product_owner", "business_analyst", "solution_architect", "security"],
        ["product_owner", "security"],
    ),
    "new_feature": (["product_owner", "business_analyst"], ["product_owner"]),
    "ui_enhancement": (["product_owner", "business_analyst"], ["product_owner"]),
    "bug_fix": (["product_owner", "business_analyst"], ["product_owner"]),
}
MARK = "Stakeholder roles simplified for the business requirement phase (migration 0017)."


def upgrade() -> None:
    conn = op.get_bind()
    rows = conn.execute(
        sa.text(
            "SELECT id, code, version, name, description, requirement_type, mandatory_sections, "
            "question_bank, min_quality_score, ai_authority FROM policies.templates "
            "WHERE is_active AND code = ANY(:codes)"
        ),
        {"codes": list(ROLES)},
    ).mappings()
    for row in list(rows):
        stakeholders, approval = ROLES[row["code"]]
        bank = [
            {
                **q,
                "suggested_role": q.get("suggested_role")
                if q.get("suggested_role") in PHASE_ROLES or q.get("suggested_role") is None
                else "business_analyst",
            }
            for q in row["question_bank"]
        ]
        conn.execute(
            sa.text("UPDATE policies.templates SET is_active = false WHERE id = :id"),
            {"id": row["id"]},
        )
        conn.execute(
            sa.text(
                """
                INSERT INTO policies.templates
                    (code, version, name, description, requirement_type, is_active,
                     mandatory_sections, mandatory_stakeholder_roles, approval_roles,
                     question_bank, min_quality_score, ai_authority, created_by, updated_by)
                VALUES (:code, :version, :name, :description, :requirement_type, true,
                        CAST(:sections AS jsonb), CAST(:stakeholders AS varchar(40)[]),
                        CAST(:approval AS varchar(40)[]), CAST(:bank AS jsonb), :min_score,
                        CAST(:ai AS jsonb), CAST(:system AS uuid), CAST(:system AS uuid))
                """
            ),
            {
                "code": row["code"],
                "version": row["version"] + 1,
                "name": row["name"],
                "description": ((row["description"] or "") + " " + MARK).strip(),
                "requirement_type": row["requirement_type"],
                "sections": json.dumps(row["mandatory_sections"]),
                "stakeholders": "{" + ",".join(stakeholders) + "}",
                "approval": "{" + ",".join(approval) + "}",
                "bank": json.dumps(bank),
                "min_score": row["min_quality_score"],
                "ai": json.dumps(row["ai_authority"]),
                "system": SYSTEM,
            },
        )


def downgrade() -> None:
    conn = op.get_bind()
    for row in list(
        conn.execute(
            sa.text(
                "SELECT id, code, version FROM policies.templates "
                "WHERE is_active AND description LIKE :mark"
            ),
            {"mark": f"%{MARK}"},
        ).mappings()
    ):
        conn.execute(sa.text("DELETE FROM policies.templates WHERE id = :id"), {"id": row["id"]})
        conn.execute(
            sa.text(
                "UPDATE policies.templates SET is_active = true "
                "WHERE code = :code AND version = :version"
            ),
            {"code": row["code"], "version": row["version"] - 1},
        )
