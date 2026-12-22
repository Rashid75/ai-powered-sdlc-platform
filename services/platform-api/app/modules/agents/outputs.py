"""Structured output contracts for each agent. Model output is validated against these before
anything is stored; extra fields are rejected."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Str = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FindingOut(_Out):
    kind: Literal[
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
    title: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
        | None
    ) = Field(default=None, description="Short headline, e.g. 'User roles are not defined'")
    text: Str
    severity: Literal["low", "medium", "high"]
    section: str | None
    citations: list[Short] = Field(
        default_factory=list,
        max_length=5,
        description="Refs from read_project_knowledge this finding is based on, e.g. 'REQ-012' or "
        "'REQ-012/BR-01'. Required for conflict, duplicate, impact, reuse and dependency.",
    )


class DraftQuestion(_Out):
    text: Str
    rationale: Str | None
    section: str | None
    suggested_role: str | None
    mandatory: bool
    options: list[Short] = Field(max_length=10)
    finding_index: int | None = Field(description="Index into findings this question resolves")


class Profile(_Out):
    impact: Literal["low", "medium", "high"]
    impact_reason: Short = Field(description="Why, e.g. 'money movement'")
    systems: list[Short] = Field(default_factory=list, max_length=10)


class AnalysisOutput(_Out):
    summary: Str = Field(description="Two or three sentences: what is asked and what is missing")
    profile: Profile | None = None
    findings: list[FindingOut] = Field(max_length=40)
    questions: list[DraftQuestion] = Field(max_length=30)


class AnswerPosition(_Out):
    question_key: str
    position: Str = Field(description="What this answer says on the point, in its own words")


class AnswerConflict(_Out):
    title: Short
    description: Str = Field(description="Why both cannot be true")
    positions: list[AnswerPosition] = Field(max_length=6)


class UndecidedPoint(_Out):
    title: Short
    description: Str = Field(description="What the answer leaves open, quoting it")
    question_key: str
    follow_up_question: Str


class AnswerCheckOutput(_Out):
    summary: Str
    conflicts: list[AnswerConflict] = Field(max_length=10)
    undecided: list[UndecidedPoint] = Field(max_length=10)


class SourceRef(_Out):
    source_type: Literal["manual", "answer", "decision", "document", "question"]
    reference: Short


class GeneratedItem(_Out):
    ref: str = Field(description="Local id, e.g. 'us1', used by children as parent_ref")
    item_type: Literal[
        "business_rule",
        "user_story",
        "acceptance_criterion",
        "nfr",
        "constraint",
        "edge_case",
        "assumption",
        "functional_requirement",
    ]
    title: Short
    body: dict[str, str]
    section: str | None
    parent_ref: str | None
    confidence: float = Field(ge=0, le=1)
    sources: list[SourceRef] = Field(max_length=5)


class GenerationOutput(_Out):
    summary: Str
    items: list[GeneratedItem] = Field(max_length=80)


class QualityDimension(_Out):
    name: Literal[
        "completeness", "clarity", "testability", "consistency", "traceability", "confirmation"
    ]
    score: int = Field(ge=0, le=100)
    comment: Str


class QualityIssue(_Out):
    severity: Literal["low", "medium", "high"]
    item_key: str | None
    text: Str


class QualityOutput(_Out):
    summary: Str
    overall_score: int = Field(ge=0, le=100)
    dimensions: list[QualityDimension] = Field(max_length=6)
    issues: list[QualityIssue] = Field(max_length=60)
