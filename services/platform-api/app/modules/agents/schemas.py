from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class AgentInfo(BaseModel):
    key: str
    name: str
    description: str
    task: str
    prompt_version: str
    context_tools: list[str]
    authority_flag: str | None
    is_enabled: bool


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_key: str


class RunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    agent_key: str
    requirement_id: UUID
    status: str
    prompt_version: str
    context_tools: list[str]
    provider_kind: str | None
    provider_name: str | None
    model_id: str | None
    summary: str | None
    error: str | None
    input_tokens: int
    output_tokens: int
    # None: the model has no price, so the cost is unknown.
    cost_usd: Decimal | None
    created_at: datetime
    created_by: UUID
    started_at: datetime | None
    finished_at: datetime | None


class RunDetailOut(RunOut):
    output: dict[str, Any] | None
    input_hash: str | None


class AgentToggle(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_enabled: bool
    notes: Annotated[str, StringConstraints(max_length=1000)] | None = None


class EvaluationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rating: int = Field(ge=1, le=5)
    comment: Annotated[str, StringConstraints(max_length=2000)] | None = None


# ---------------------------------------------------------------- AI analysis screen


class AnalysisRun(BaseModel):
    id: UUID
    status: str
    summary: str | None
    error: str | None
    provider_kind: str | None
    model_id: str | None
    prompt_version: str
    created_at: datetime
    finished_at: datetime | None
    sources: int


class SimilarRequirement(BaseModel):
    id: UUID
    key: str
    title: str


class AnalysisProfile(BaseModel):
    type: str
    impact: str | None
    impact_reason: str | None
    systems: list[str]
    similar: list[SimilarRequirement]


class Citation(BaseModel):
    """A source an existing-system finding is based on: another requirement, one of its items, or
    an accepted statement of its documentation."""

    ref: str
    requirement_id: UUID | None = None
    requirement_key: str | None = None
    title: str
    # approved, in_progress, documentation (project-level "Current system" documents), or code
    # (an entry of the code index: repository, file and line at a commit; never code)
    status: str
    document_id: UUID | None = None
    repository_id: UUID | None = None
    snapshot_id: UUID | None = None
    path: str | None = None
    line: int | None = None
    commit_sha: str | None = None


class AnalysisFinding(BaseModel):
    id: UUID
    kind: str
    title: str | None
    text: str
    severity: str
    question_id: UUID | None
    question_key: str | None
    citations: list[Citation] = []


class AnalysisGrounding(BaseModel):
    """What the latest run checked the requirement against, and what changed since."""

    requirements_checked: int
    documents_checked: int
    passages: int
    new_answers: int
    code_repositories: int = 0
    code_passages: int = 0


class AnalysisQuestions(BaseModel):
    drafts: int
    mandatory: int
    optional: int
    sections: list[str]


class AnalysisView(BaseModel):
    """Everything the AI analysis stage screen shows, assembled from the latest analyst run."""

    run: AnalysisRun | None
    grounding: AnalysisGrounding | None = None
    profile: AnalysisProfile
    findings: list[AnalysisFinding]
    questions: AnalysisQuestions
