"""Requirement domain vocabulary (docs/architecture/domain-model.md)."""

from typing import Literal

Stage = Literal[
    "intake",
    "ai_analysis",
    "stakeholders",
    "discovery",
    "consolidation",
    "generation",
    "validation",
    "approval",
    "handoff",
]
STAGES: tuple[Stage, ...] = (
    "intake",
    "ai_analysis",
    "stakeholders",
    "discovery",
    "consolidation",
    "generation",
    "validation",
    "approval",
    "handoff",
)
Status = Literal[
    "draft", "in_clarification", "in_review", "changes_requested", "approved", "rejected"
]
STATUSES: tuple[Status, ...] = (
    "draft",
    "in_clarification",
    "in_review",
    "changes_requested",
    "approved",
    "rejected",
)
Priority = Literal["low", "medium", "high", "critical"]
IntakeChannel = Literal["form", "free_text", "document", "meeting_notes"]

ItemType = Literal[
    "business_rule",
    "user_story",
    "acceptance_criterion",
    "nfr",
    "constraint",
    "edge_case",
    "assumption",
    "functional_requirement",
]
ITEM_PREFIX: dict[str, str] = {
    "business_rule": "BR",
    "user_story": "US",
    "acceptance_criterion": "AC",
    "nfr": "NFR",
    "constraint": "CON",
    "edge_case": "EC",
    "assumption": "AS",
    "functional_requirement": "FR",
}
ConfirmationState = Literal[
    "draft", "ai_suggestion", "stakeholder_confirmed", "approved", "rejected"
]
Origin = Literal["manual", "ai", "document", "stakeholder", "template"]
SourceType = Literal["document", "question", "answer", "decision", "manual", "meeting"]
FindingKind = Literal[
    "gap",
    "ambiguity",
    "assumption",
    "scope_question",
    "risk",
    "conflict",
    "duplicate",
    "impact",
    "reuse",
    "dependency",
    "decision",
]
EXISTING_SYSTEM_KINDS = frozenset({"conflict", "duplicate", "impact", "reuse", "dependency"})
FindingStatus = Literal["open", "resolved", "dismissed"]
Severity = Literal["low", "medium", "high"]
VersionStatus = Literal["draft", "in_approval", "approved", "superseded"]
TraceTarget = Literal["item", "test_case", "external_issue", "design"]
LinkType = Literal["refines", "verifies", "implements", "derives", "relates"]
NFRCategory = Literal[
    "security",
    "performance",
    "availability",
    "usability",
    "compliance",
    "audit",
    "scalability",
    "maintainability",
    "data",
]
