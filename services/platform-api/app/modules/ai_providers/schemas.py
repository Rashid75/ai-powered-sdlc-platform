from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.shared import secrets

Kind = Literal["anthropic", "openai", "gemini", "openai_compatible"]
Classification = Literal["internal", "confidential", "restricted"]
# What a model can do, as far as the router needs to know: answer in a given JSON shape (every
# task needs this) and take a temperature.
Capability = Literal["structured_output", "temperature"]
Effort = Literal["low", "medium", "high", "xhigh", "max"]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]


def _check_ref(value: str | None) -> str | None:
    if value is not None and not secrets.valid_ref(value):
        raise ValueError("secret_ref must be UPPER_SNAKE_CASE (the value is never stored)")
    # AI keys live in their own namespace, so a provider can never pick up another
    # integration's secret.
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
    # Needed to switch off a provider that tasks are using.
    confirm_in_use: bool = False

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
    # Last connection test (null: never tested).
    tested_at: datetime | None = None
    test_ok: bool | None = None
    test_message: str | None = None


class ModelIn(_In):
    provider_id: UUID
    model_id: Annotated[str, StringConstraints(min_length=2, max_length=100)]
    display_name: Name
    effort: Effort | None = None
    max_output_tokens: int = Field(default=16000, ge=256, le=64000)
    max_input_tokens: int | None = Field(default=None, ge=256)
    capabilities: list[Capability] = ["structured_output"]
    # USD per million tokens; null when not known, so costs are not shown as zero.
    input_cost_per_mtok: Decimal | None = Field(default=None, ge=0)
    output_cost_per_mtok: Decimal | None = Field(default=None, ge=0)
    allow_refusal_fallback: bool = False
    is_enabled: bool = True


class ModelUpdate(_In):
    display_name: Name | None = None
    effort: Effort | None = None
    max_output_tokens: int | None = Field(default=None, ge=256, le=64000)
    max_input_tokens: int | None = Field(default=None, ge=256)
    capabilities: list[Capability] | None = None
    input_cost_per_mtok: Decimal | None = Field(default=None, ge=0)
    output_cost_per_mtok: Decimal | None = Field(default=None, ge=0)
    allow_refusal_fallback: bool | None = None
    is_enabled: bool | None = None
    # Needed to switch off a model that tasks are using.
    confirm_in_use: bool = False


class ModelOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    provider_id: UUID
    model_id: str
    display_name: str
    effort: str | None
    max_output_tokens: int
    max_input_tokens: int | None
    capabilities: list[str]
    input_cost_per_mtok: Decimal | None
    output_cost_per_mtok: Decimal | None
    allow_refusal_fallback: bool
    is_enabled: bool


class TaskIn(_In):
    """The whole configuration of a task: what is left out goes back to its default."""

    model_pk: UUID | None = None
    fallback_model_pk: UUID | None = None
    temperature: Decimal | None = Field(default=None, ge=0, le=2, decimal_places=2)
    max_output_tokens: int | None = Field(default=None, ge=256, le=64000)
    timeout_seconds: int = Field(default=60, ge=5, le=120)
    retry_count: int = Field(default=1, ge=0, le=3)
    is_active: bool = True


class TaskOut(BaseModel):
    key: str
    name: str
    description: str
    # What the task covers; empty when nothing in the platform uses it yet.
    steps: list[str]
    model_pk: UUID | None
    fallback_model_pk: UUID | None
    temperature: Decimal | None
    max_output_tokens: int | None
    timeout_seconds: int
    retry_count: int
    is_active: bool


class BudgetIn(_In):
    project_id: UUID | None = None
    monthly_token_limit: int = Field(ge=0)


class UsageRow(BaseModel):
    """Attempts of one step on one model."""

    task: str
    step: str
    provider_name: str
    provider_kind: str
    model_id: str
    calls: int
    succeeded: int
    failed: int
    fallback_calls: int
    input_tokens: int
    output_tokens: int
    # Known costs only; unpriced_calls used tokens on a model without a price.
    cost_usd: Decimal
    unpriced_calls: int
    avg_latency_ms: int | None


class UsageSummary(BaseModel):
    """This month. An execution is one request, whatever its number of attempts."""

    month_tokens: int
    monthly_token_limit: int | None
    executions: int
    succeeded: int
    failed: int
    used_fallback: int
    # Of successful executions, retries and fallback included.
    avg_duration_ms: int | None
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


class TaskSaved(BaseModel):
    """What applies now, and the model changes that wait for a second administrator."""

    task: TaskOut
    pending: list[ChangeRequestOut]


class DecisionNoteIn(_In):
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None = None
