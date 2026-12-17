from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

IssueKey = Annotated[
    str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z][A-Za-z0-9]{1,9}-\d{1,7}$")
]


class ConnectionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["simulated", "live"] = "simulated"
    base_url: Annotated[str, StringConstraints(max_length=300)] | None = None
    jira_project_key: Annotated[str, StringConstraints(pattern=r"^[A-Z][A-Z0-9]{1,9}$")]
    account_email: Annotated[str, StringConstraints(max_length=320)] | None = None
    secret_ref: str | None = None
    epic_issue_type: str = "Epic"
    story_issue_type: str = "Story"
    is_enabled: bool = True

    @field_validator("secret_ref")
    @classmethod
    def _not_an_ai_secret(cls, value: str | None) -> str | None:
        # AI provider keys (AI_*) are reserved for the AI gateway and cannot be reused here.
        if value is not None and value.startswith("AI_"):
            raise ValueError("AI_* secrets are reserved for AI providers")
        return value


class ConnectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    project_id: UUID
    mode: str
    base_url: str | None
    jira_project_key: str
    account_email: str | None
    secret_ref: str | None
    secret_configured: bool = False
    epic_issue_type: str
    story_issue_type: str
    is_enabled: bool
    updated_at: datetime


class LinkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    requirement_id: UUID
    item_id: UUID | None
    external_key: str
    url: str | None
    direction: str
    created_at: datetime


class JobItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    kind: str
    title: str
    status: str
    external_key: str | None
    error: str | None
    attempts: int


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    requirement_id: UUID
    version_label: str
    status: str
    attempts: int
    summary: str | None
    created_at: datetime
    updated_at: datetime
    items: list[JobItemOut] = Field(default_factory=list)


class ImportIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: IssueKey
    summary: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=250)]
    description: Annotated[str, StringConstraints(max_length=20000)] | None = None
    issue_type: str = "Story"


class ImportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    issues: list[ImportIssue] = Field(default_factory=list, max_length=100)
    keys: list[IssueKey] = Field(default_factory=list, max_length=100)
