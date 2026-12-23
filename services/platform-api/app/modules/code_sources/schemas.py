from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class RepositoryConnect(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Always "app": through a GitHub App installation linked to the project (the only way).
    auth_method: Literal["app"] = "app"
    installation_id: Annotated[int, Field(gt=0)]
    repository: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]
    branch: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None
    # The person connecting confirms they are authorised to share this code with the platform.
    authorised: Literal[True]


class RepositoryDisconnect(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=500)]


class SnapshotOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    repository_id: UUID
    commit_sha: str
    commit_date: datetime | None
    ref: str
    mode: str
    status: str
    file_count: int
    total_bytes: int
    skipped: dict[str, Any]
    redactions: dict[str, Any]
    languages: dict[str, Any]
    error: str | None
    started_at: datetime | None
    finished_at: datetime | None
    superseded_at: datetime | None
    base_snapshot_id: UUID | None
    changed_files: int
    reused_files: int
    deleted_files: int
    index_stats: dict[str, Any]
    details_purged_at: datetime | None
    created_at: datetime
    created_by: UUID
    created_by_name: str | None = None


class RepositoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    provider: str
    github_id: int
    owner: str
    name: str
    full_name: str
    visibility: str
    auth_method: str
    installation_id: int | None
    default_branch: str
    tracked_branch: str
    status: str
    latest_commit_sha: str | None
    last_checked_at: datetime | None
    disconnected_at: datetime | None
    created_at: datetime
    created_by: UUID
    created_by_name: str | None = None
    # The newest completed analysis (what the system knowledge is based on), and the newest
    # analysis of any status (e.g. one that failed).
    current_snapshot: SnapshotOut | None = None
    latest_snapshot: SnapshotOut | None = None
    # The tracked branch has moved on since the current analysis (found by "Check for updates",
    # a push webhook, or an analysis request).
    stale: bool = False


class SnapshotFileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    path: str
    language: str
    size_bytes: int
    blob_sha: str
    redactions: int


class SnapshotFilePage(BaseModel):
    items: list[SnapshotFileOut]
    total: int


class GitHubStatus(BaseModel):
    """What the deployment allows (no secret values)."""

    api_host: str
    web_host: str
    # Connections are possible when the GitHub App, its sign-in and its URL name are configured.
    app_configured: bool


class GitHubAuthorize(BaseModel):
    url: str
    state: str


class InstallationLink(BaseModel):
    """GitHub's answer when the person comes back from installing the App (with an installation
    id) or from signing in to link installations that already exist (without one)."""

    model_config = ConfigDict(extra="forbid")

    installation_id: Annotated[int, Field(gt=0)] | None = None
    code: Annotated[str, StringConstraints(min_length=1, max_length=100)]
    state: Annotated[str, StringConstraints(min_length=1, max_length=2000)]


class InstallationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    installation_id: int
    account_login: str
    account_type: str
    repository_selection: str
    status: str
    created_at: datetime


class InstallationRepository(BaseModel):
    github_id: int
    full_name: str
    visibility: str
    default_branch: str


class SymbolOut(BaseModel):
    """Something found in the code: a name and where it is, never code."""

    model_config = ConfigDict(from_attributes=True)

    path: str
    line: int
    kind: str
    name: str
    detail: str | None
    language: str


class SymbolPage(BaseModel):
    items: list[SymbolOut]
    total: int


class DependencyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    manifest_path: str
    ecosystem: str
    name: str
    version: str | None


class DependencyPage(BaseModel):
    items: list[DependencyOut]
    total: int


class WebhookResult(BaseModel):
    event: str
    handled: bool
    detail: str
