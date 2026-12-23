"""The interface every source-code provider implements. GitHub is the only one today
(github.GitHubProvider); the service depends on this interface, not on GitHub.

A provider is read-only: it describes a repository, resolves a branch to a commit and hands out
that commit's archive as a temporary file. It never writes to the provider and never stores
anything itself."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from http import HTTPStatus
from typing import IO, Literal

from app.core.errors import AppError, BusinessRuleError

# How a connection reaches the code host: through a GitHub App installation linked to the
# project, the only way. (Older rows may still say 'pat' or 'public', from the temporary token
# option that was removed; they can no longer be analysed.) Nothing that analyses or indexes code
# looks at this.
AuthMethod = Literal["app"]


@dataclass(frozen=True)
class Credentials:
    method: AuthMethod
    installation_id: int


@dataclass(frozen=True)
class RepoRef:
    owner: str
    repo: str

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.repo}"


@dataclass(frozen=True)
class RepoInfo:
    github_id: int
    owner: str
    name: str
    full_name: str
    visibility: str
    default_branch: str
    installation_id: int | None = None

    @property
    def ref(self) -> RepoRef:
        return RepoRef(self.owner, self.name)


@dataclass(frozen=True)
class Branch:
    name: str
    sha: str


@dataclass(frozen=True)
class CommitInfo:
    sha: str
    date: datetime | None
    parents: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class TreeEntry:
    path: str
    blob_sha: str
    size: int


@dataclass(frozen=True)
class Tree:
    entries: list[TreeEntry]
    # GitHub cuts very large trees short; callers fall back to the archive then.
    truncated: bool = False


@dataclass(frozen=True)
class InstallationInfo:
    installation_id: int
    account_login: str
    account_type: str
    account_id: int
    repository_selection: str
    permissions: dict[str, str]
    suspended: bool = False


class ProviderError(BusinessRuleError):
    """The provider could not be reached or refused the request (message safe to show)."""


class ProviderAccessError(ProviderError):
    """The platform cannot see the repository (not found, no permission, app not installed)."""


class InstallationRevokedError(ProviderAccessError):
    """The App installation itself is gone or suspended (affects every repository it covered)."""


class ProviderRateLimitError(AppError):
    status_code = HTTPStatus.SERVICE_UNAVAILABLE
    code = "provider_rate_limited"
    message = "The code host's rate limit for the platform is reached. Try again later."


class RepositoryProvider(ABC):
    """Read-only access to one code host for the duration of one piece of work."""

    name: str
    auth_method: AuthMethod

    def __enter__(self) -> "RepositoryProvider":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    @abstractmethod
    def close(self) -> None: ...

    @abstractmethod
    def get_repository(self, repo: RepoRef) -> RepoInfo:
        """Raises ProviderAccessError if the platform cannot see the repository."""

    @abstractmethod
    def list_branches(self, repo: RepoRef, limit: int = 500) -> list[Branch]: ...

    @abstractmethod
    def resolve_commit(self, repo: RepoRef, ref: str | None) -> tuple[str, str]:
        """(ref used, full commit SHA). With no ref, the default branch."""

    @abstractmethod
    def get_commit(self, repo: RepoRef, sha: str) -> CommitInfo: ...

    @abstractmethod
    def get_tree(self, repo: RepoRef, sha: str) -> Tree:
        """Every file (blob) of the commit with its git blob SHA and size. No contents."""

    @abstractmethod
    def get_file(self, repo: RepoRef, sha: str, path: str, max_bytes: int) -> bytes:
        """One file's bytes at that commit, for in-memory processing only (never stored)."""

    @abstractmethod
    def download_archive(self, repo: RepoRef, sha: str) -> IO[bytes]:
        """The commit's .tar.gz archive in a temporary file, deleted when closed."""
