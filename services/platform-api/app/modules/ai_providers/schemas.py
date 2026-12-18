from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.shared import secrets

Kind = Literal["local_heuristic", "anthropic", "openai_compatible"]
Classification = Literal["internal", "confidential", "restricted"]
Task = Literal[
    "requirement_analysis",
    "stakeholder_analysis",
    "requirement_generation",
    "quality_check",
    "document_extraction",
    "answer_synthesis",
    "answer_assist",
]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]


def _check_ref(value: str | None) -> str | None:
    if value is not None and not secrets.valid_ref(value):
        raise ValueError("secret_ref must be UPPER_SNAKE_CASE (the value is never stored)")
    # AI keys live in their own namespace, so a provider can never pick up another
    # integration's secret (e.g. the Jira token).
    if value is not None and not value.startswith("AI_"):
        raise ValueError("AI provider secrets must be named AI_<NAME> (APP_SECRET_AI_<NAME>)")
    return value


def _check_https(value: str | None) -> str | None:
    if not value:
        return value
    parts = urlsplit(value)
    if secrets.host_of(value) is None or parts.query or parts.fragment:
        raise ValueError("base_url must be https on port 443, with no credentials or query")
    return value


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProviderIn(_In):
    name: Name
    kind: Kind
    base_url: Annotated[str, StringConstraints(max_length=300)] | None = None
    secret_ref: str | None = Field(
        default=None, description="Env var APP_SECRET_<REF> holds the key"
    )
    data_residency: Annotated[str, StringConstraints(min_length=2, max_length=100)]
    max_classification: Classification = "internal"
    classification_justification: Annotated[str, StringConstraints(max_length=2000)] | None = None
    inference_geo: Annotated[str, StringConstraints(max_length=20)] | None = None
    is_enabled: bool = False
    notes: Annotated[str, StringConstraints(max_length=2000)] | None = None

    _ref = field_validator("secret_ref")(_check_ref)
    _https = field_validator("base_url")(_check_https)


class ProviderUpdate(_In):
    name: Name | None = None
    base_url: Annotated[str, StringConstraints(max_length=300)] | None = None
    secret_ref: str | None = None
    data_residency: Annotated[str, StringConstraints(min_length=2, max_length=100)] | None = None
    max_classification: Classification | None = None
    classification_justification: Annotated[str, StringConstraints(max_length=2000)] | None = None
    inference_geo: Annotated[str, StringConstraints(max_length=20)] | None = None
    is_enabled: bool | None = None
    notes: Annotated[str, StringConstraints(max_length=2000)] | None = None

    _ref = field_validator("secret_ref")(_check_ref)
    _https = field_validator("base_url")(_check_https)


class ProviderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    kind: str
    base_url: str | None
    secret_ref: str | None
    secret_configured: bool = False
    data_residency: str
    max_classification: str
    classification_justification: str | None
    inference_geo: str | None
    is_enabled: bool
    notes: str | None
    updated_at: datetime
    # Where calls go, and whether the server allows this provider's key to be sent there
    # (APP_SECRET_HOSTS_<REF>, set by the deployment, not in the app).
    target_host: str | None = None
    allowed_hosts: list[str] = []
    host_allowed: bool = False


class ModelIn(_In):
    provider_id: UUID
    model_id: Annotated[str, StringConstraints(min_length=2, max_length=100)]
    display_name: Name
    effort: Literal["low", "medium", "high", "xhigh", "max"] | None = None
    max_output_tokens: int = Field(default=16000, ge=256, le=64000)
    input_cost_per_mtok: Decimal = Field(default=Decimal(0), ge=0)
    output_cost_per_mtok: Decimal = Field(default=Decimal(0), ge=0)
    allow_refusal_fallback: bool = False
    is_enabled: bool = True


class ModelUpdate(_In):
    display_name: Name | None = None
    effort: Literal["low", "medium", "high", "xhigh", "max"] | None = None
    max_output_tokens: int | None = Field(default=None, ge=256, le=64000)
    input_cost_per_mtok: Decimal | None = Field(default=None, ge=0)
    output_cost_per_mtok: Decimal | None = Field(default=None, ge=0)
    allow_refusal_fallback: bool | None = None
    is_enabled: bool | None = None


class ModelOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    provider_id: UUID
    model_id: str
    display_name: str
    effort: str | None
    max_output_tokens: int
    input_cost_per_mtok: Decimal
    output_cost_per_mtok: Decimal
    allow_refusal_fallback: bool
    is_enabled: bool


class RouteIn(_In):
    model_pk: UUID
    is_enabled: bool = True


class RouteOut(BaseModel):
    task: str
    model_pk: UUID
    model_name: str
    provider_name: str
    provider_kind: str
    max_classification: str
    is_enabled: bool


class BudgetIn(_In):
    project_id: UUID | None = None
    monthly_token_limit: int = Field(ge=0)


class UsageRow(BaseModel):
    task: str
    provider_kind: str
    model_id: str
    calls: int
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal
    blocked_or_failed: int


class UsageSummary(BaseModel):
    month_tokens: int
    monthly_token_limit: int | None
    rows: list[UsageRow]


class ChangeRequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    action: str
    target_id: UUID
    payload: dict[str, Any]
    summary: str
    status: str
    created_by: UUID
    requested_by_name: str | None = None
    created_at: datetime
    decided_by: UUID | None
    decided_by_name: str | None = None
    decided_at: datetime | None
    decision_note: str | None


class DecisionNoteIn(_In):
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None = None
