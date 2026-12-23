"""Read-only access to GitHub (github.com or GitHub Enterprise Server): the GitHubProvider.

Access is through the platform's **GitHub App** only (``APP_GITHUB_APP_ID`` + private key
``APP_SECRET_GITHUB_APP_KEY``). For each repository the provider signs a short JWT with the key
and asks for an installation token limited to that one repository and to ``contents: read`` and
``metadata: read``. The token lasts about an hour and lives only in this object's memory; nothing
is cached across requests. The key never leaves the process.

Every call is retried on network errors and 5xx answers, with exponential backoff and jitter.
Rate limits are honoured: a short wait (``Retry-After`` or the reset time) is waited out, a long
one fails with a message saying when to try again.

GitHub answers an archive request with a redirect to a download host. Redirects are followed by
hand: the target must be https and the API host or a download host (``APP_GITHUB_DOWNLOAD_HOSTS``,
default ``codeload.github.com``), and no credential is ever sent there (the redirect URL carries
its own short-lived authorisation). Nothing here logs repository content."""

import logging
import random
import re
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import IO, Any, TypeVar
from urllib.parse import quote, urlsplit

import httpx2
import jwt

from app.core.config import Settings
from app.core.errors import AppError, BusinessRuleError, ValidationFailedError
from app.modules.code_sources.provider import (
    AuthMethod,
    Branch,
    CommitInfo,
    Credentials,
    InstallationInfo,
    InstallationRevokedError,
    ProviderAccessError,
    ProviderError,
    ProviderRateLimitError,
    RepoInfo,
    RepoRef,
    RepositoryProvider,
    Tree,
    TreeEntry,
)
from app.shared import secrets

logger = logging.getLogger(__name__)

APP_KEY_REF = "GITHUB_APP_KEY"
API_VERSION = "2022-11-28"
USER_AGENT = "ai-sdlc-platform"
_OWNER = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
_REPO = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
_REF = re.compile(r"^[A-Za-z0-9._/-]{1,200}$")
_SHA = re.compile(r"^[0-9a-f]{40}$")
_RETRY_STATUS = {500, 502, 503, 504}
T = TypeVar("T")


def parse_repository(value: str, web_host: str) -> RepoRef:
    """'owner/repo' or 'https://<web_host>/owner/repo(.git)'. Any other host is refused."""
    raw = value.strip()
    if "://" in raw:
        parts = urlsplit(raw)
        if parts.scheme != "https" or (parts.hostname or "").lower() != web_host.lower():
            raise ValidationFailedError(f"Only https://{web_host}/<owner>/<repository> is accepted")
        if parts.username or parts.password or parts.query or parts.fragment:
            raise ValidationFailedError("The repository address must not contain credentials")
        raw = parts.path
    segments = [s for s in raw.strip("/").split("/") if s]
    if len(segments) != 2:
        raise ValidationFailedError("Give the repository as <owner>/<repository>")
    owner, repo = segments[0], segments[1].removesuffix(".git")
    if not _OWNER.match(owner) or not _REPO.match(repo) or repo in {".", ".."}:
        raise ValidationFailedError("That is not a valid GitHub repository name")
    return RepoRef(owner, repo)


def valid_ref(ref: str) -> bool:
    return bool(_REF.match(ref)) and ".." not in ref and not ref.startswith("/")


@dataclass(frozen=True)
class AppCredentials:
    app_id: str
    private_key: str = field(repr=False)


def app_credentials(settings: Settings) -> AppCredentials | None:
    """The GitHub App's id and key if both are configured, else None."""
    if not settings.github_app_id or not secrets.is_configured(APP_KEY_REF):
        return None
    # Secrets managers and .env files often hold a PEM on one line with literal "\n".
    key = secrets.resolve_local(APP_KEY_REF).replace("\\n", "\n")
    return AppCredentials(settings.github_app_id, key)


def app_configured(settings: Settings) -> bool:
    return bool(settings.github_app_id and secrets.is_configured(APP_KEY_REF))


class _Retry(Exception):  # noqa: N818 - control flow, not an error
    def __init__(self, final: AppError, wait: float | None = None) -> None:
        super().__init__(final.message)
        self.final, self.wait = final, wait


def _headers(accept: str, token: str | None) -> dict[str, str]:
    headers = {"Accept": accept, "X-GitHub-Api-Version": API_VERSION, "User-Agent": USER_AGENT}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


class GitHubHttp:
    """HTTP to GitHub with retries, backoff and rate-limit handling. Shared by the provider and
    the user access check. Never follows redirects by itself."""

    def __init__(
        self,
        *,
        timeout_seconds: int,
        max_retries: int,
        max_wait_seconds: int,
        transport: httpx2.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._client = httpx2.Client(
            timeout=timeout_seconds, follow_redirects=False, transport=transport
        )
        self._retries, self._max_wait, self._sleep = max_retries, max_wait_seconds, sleep

    def close(self) -> None:
        self._client.close()

    @staticmethod
    def _backoff(attempt: int) -> float:
        # Jitter spreads retries out; it is not a security value.
        return float(min(8.0, 0.5 * 2**attempt) * random.uniform(1.0, 1.25))  # noqa: S311

    def check(self, r: httpx2.Response) -> None:
        """Raise _Retry for answers worth retrying (or ProviderRateLimitError if the wait is
        too long). Other answers are left to the caller."""
        remaining = r.headers.get("x-ratelimit-remaining")
        limited = r.status_code == 429 or (
            r.status_code == 403 and (remaining == "0" or "retry-after" in r.headers)
        )
        if limited:
            wait: float | None = None
            reset_at: datetime | None = None
            if r.headers.get("retry-after", "").isdigit():
                wait = float(r.headers["retry-after"])
            elif r.headers.get("x-ratelimit-reset", "").isdigit():
                reset_at = datetime.fromtimestamp(int(r.headers["x-ratelimit-reset"]), UTC)
                wait = max(0.0, reset_at.timestamp() - time.time())
            when = f" Try again after {reset_at:%H:%M} UTC." if reset_at else " Try again later."
            final = ProviderRateLimitError(
                f"GitHub's rate limit for the platform is reached.{when}"
            )
            if wait is not None and wait > self._max_wait:
                raise final
            raise _Retry(final, wait)
        if r.status_code in _RETRY_STATUS:
            raise _Retry(ProviderError(f"GitHub is not available (HTTP {r.status_code})"))

    def attempts(self, call: Callable[[], T]) -> T:
        """Run `call` (one attempt) with retries."""
        for attempt in range(self._retries + 1):
            try:
                return call()
            except _Retry as retry:
                if attempt == self._retries:
                    raise retry.final from None
                logger.warning("github_retry", extra={"attempt": attempt + 1, "reason": str(retry)})
                self._sleep(retry.wait if retry.wait is not None else self._backoff(attempt))
            except httpx2.TransportError as exc:
                if attempt == self._retries:
                    raise ProviderError(
                        f"GitHub could not be reached ({type(exc).__name__})"
                    ) from exc
                logger.warning(
                    "github_retry", extra={"attempt": attempt + 1, "reason": type(exc).__name__}
                )
                self._sleep(self._backoff(attempt))
        raise AssertionError("unreachable")  # pragma: no cover

    def request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        json: Any = None,
        data: dict[str, str] | None = None,
        auth: tuple[str, str] | None = None,
    ) -> httpx2.Response:
        def once() -> httpx2.Response:
            r = self._client.request(method, url, headers=headers, json=json, data=data, auth=auth)
            self.check(r)
            return r

        return self.attempts(once)

    def stream(self, url: str, headers: dict[str, str]) -> Any:
        return self._client.stream("GET", url, headers=headers)


class _AppJwt:
    """Signs the short JWT that identifies the GitHub App itself (never sent to the browser)."""

    def __init__(self, app: AppCredentials | None) -> None:
        self._app = app

    def __call__(self) -> str:
        if self._app is None:
            raise BusinessRuleError(
                "The GitHub App is not configured on the server (APP_GITHUB_APP_ID and "
                "APP_SECRET_GITHUB_APP_KEY)"
            )
        now = int(time.time())
        # Backdated a minute for clock drift; GitHub allows at most ten minutes.
        claims = {"iat": now - 60, "exp": now + 540, "iss": self._app.app_id}
        try:
            return jwt.encode(claims, self._app.private_key, algorithm="RS256")
        except (ValueError, TypeError, jwt.PyJWTError) as exc:
            raise BusinessRuleError(
                "APP_SECRET_GITHUB_APP_KEY is not a valid GitHub App private key"
            ) from exc


def _http_from(settings: Settings, transport: httpx2.BaseTransport | None = None) -> GitHubHttp:
    return GitHubHttp(
        timeout_seconds=settings.github_timeout_seconds,
        max_retries=settings.github_max_retries,
        max_wait_seconds=settings.github_max_retry_wait_seconds,
        transport=transport,
    )


def _mint(
    http: GitHubHttp,
    api: str,
    app_jwt: Callable[[], str],
    installation_id: int,
    repositories: list[str] | None,
) -> str:
    """An installation token limited to Contents: read and Metadata: read (and, when given, to
    these repositories). Lasts about an hour; kept only in memory by the caller."""
    body: dict[str, Any] = {"permissions": {"contents": "read", "metadata": "read"}}
    if repositories is not None:
        body["repositories"] = repositories
    r = http.request(
        "POST",
        f"{api}/app/installations/{installation_id}/access_tokens",
        headers=_headers("application/vnd.github+json", app_jwt()),
        json=body,
    )
    if r.status_code == 404:
        raise InstallationRevokedError(
            "The platform's GitHub App installation was removed or suspended on GitHub. Link the "
            "GitHub account again."
        )
    if r.status_code in (401, 403, 422):
        raise ProviderAccessError(
            "The platform's GitHub App cannot read this repository. The installation must include "
            "it and grant Contents: read and Metadata: read."
        )
    if r.status_code >= 300:
        raise ProviderError(f"GitHub refused the request (HTTP {r.status_code})")
    token = r.json().get("token")
    if not isinstance(token, str) or not token:
        raise ProviderError("GitHub did not return an installation token")
    return token


def _repo_info(info: dict[str, Any], installation_id: int | None) -> RepoInfo:
    try:
        full_name = str(info["full_name"])
        owner, name = full_name.split("/", 1)
        result = RepoInfo(
            github_id=int(info["id"]),
            owner=owner,
            name=name,
            full_name=full_name,
            visibility="private" if info.get("private") else "public",
            default_branch=str(info.get("default_branch") or ""),
            installation_id=installation_id,
        )
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise ProviderError("GitHub returned unexpected repository details") from exc
    if not valid_ref(result.default_branch):
        raise ProviderError("The repository has no usable default branch")
    return result


class GitHubApp:
    """Installation-level calls that only the GitHub App can make: what an installation is and
    which repositories it covers. Used when linking an installation to a project."""

    def __init__(self, settings: Settings, transport: httpx2.BaseTransport | None = None) -> None:
        self._api = settings.github_api_url.rstrip("/")
        self._jwt = _AppJwt(app_credentials(settings))
        self._http = _http_from(settings, transport)

    def __enter__(self) -> "GitHubApp":
        return self

    def __exit__(self, *_: object) -> None:
        self._http.close()

    def installation(self, installation_id: int) -> InstallationInfo:
        r = self._http.request(
            "GET",
            f"{self._api}/app/installations/{installation_id}",
            headers=_headers("application/vnd.github+json", self._jwt()),
        )
        if r.status_code == 404:
            raise InstallationRevokedError("That GitHub App installation does not exist any more")
        if r.status_code >= 300:
            raise ProviderError(f"GitHub refused the request (HTTP {r.status_code})")
        data = r.json()
        try:
            account = data["account"]
            return InstallationInfo(
                installation_id=int(data["id"]),
                account_login=str(account["login"])[:100],
                account_type=str(account.get("type") or "User")[:20],
                account_id=int(account["id"]),
                repository_selection=str(data.get("repository_selection") or "selected")[:10],
                permissions={str(k): str(v) for k, v in (data.get("permissions") or {}).items()},
                suspended=bool(data.get("suspended_at")),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ProviderError("GitHub returned unexpected installation details") from exc

    def repositories(self, installation_id: int, limit: int = 1000) -> list[RepoInfo]:
        """Repositories the installation covers (the ones chosen on GitHub)."""
        token = _mint(self._http, self._api, self._jwt, installation_id, None)
        headers = _headers("application/vnd.github+json", token)
        out: list[RepoInfo] = []
        for page in range(1, limit // 100 + 1):
            r = self._http.request(
                "GET",
                f"{self._api}/installation/repositories?per_page=100&page={page}",
                headers=headers,
            )
            if r.status_code >= 300:
                raise ProviderError(f"GitHub refused the request (HTTP {r.status_code})")
            items = r.json().get("repositories") or []
            for item in items:
                try:
                    out.append(_repo_info(item, installation_id))
                except ProviderError:
                    continue  # e.g. an empty repository without a default branch
            if len(items) < 100:
                break
        return out


class GitHubProvider(RepositoryProvider):
    """Repository operations for one connection, through one GitHub App installation."""

    name = "github"

    def __init__(
        self,
        api_url: str,
        *,
        credentials: Credentials,
        timeout_seconds: int,
        max_download_bytes: int,
        app: AppCredentials | None = None,
        max_retries: int = 2,
        max_wait_seconds: int = 10,
        download_hosts: tuple[str, ...] = ("codeload.github.com",),
        transport: httpx2.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        host = secrets.host_of(api_url)
        if host is None:
            raise BusinessRuleError("APP_GITHUB_API_URL must be an https address")
        self._api = api_url.rstrip("/")
        self._host = host
        self._download_hosts = {host, *(h.strip().lower() for h in download_hosts if h.strip())}
        self._max = max_download_bytes
        self.auth_method: AuthMethod = credentials.method
        self._installation_id = credentials.installation_id
        self._jwt = _AppJwt(app)
        self._repo_tokens: dict[str, str] = {}
        if credentials.method != "app" or app is None:
            raise BusinessRuleError(
                "The GitHub App is not configured on this server (APP_GITHUB_APP_ID and "
                "APP_SECRET_GITHUB_APP_KEY)"
            )
        self._http = GitHubHttp(
            timeout_seconds=timeout_seconds,
            max_retries=max_retries,
            max_wait_seconds=max_wait_seconds,
            transport=transport,
            sleep=sleep,
        )

    @classmethod
    def from_settings(cls, settings: Settings, credentials: Credentials) -> "GitHubProvider":
        return cls(
            settings.github_api_url,
            credentials=credentials,
            timeout_seconds=settings.github_timeout_seconds,
            max_download_bytes=settings.github_max_archive_bytes,
            app=app_credentials(settings),
            max_retries=settings.github_max_retries,
            max_wait_seconds=settings.github_max_retry_wait_seconds,
            download_hosts=settings.github_download_hosts,
        )

    def close(self) -> None:
        self._http.close()

    # ------------------------------------------------------------------ credentials

    def _token(self, repo: RepoRef, *, fresh: bool = False) -> str:
        key = repo.full_name.lower()
        if fresh or key not in self._repo_tokens:
            self._repo_tokens[key] = _mint(
                self._http, self._api, self._jwt, self._installation_id, [repo.repo]
            )
        return self._repo_tokens[key]

    def _get(self, repo: RepoRef, path: str, accept: str) -> httpx2.Response:
        url = f"{self._api}{path}"
        r = self._http.request("GET", url, headers=_headers(accept, self._token(repo)))
        if r.status_code == 401:
            # The installation token expired: mint a new one once.
            r = self._http.request(
                "GET", url, headers=_headers(accept, self._token(repo, fresh=True))
            )
        if r.status_code in (401, 403, 404):
            # GitHub answers 404 for private repositories it will not show this credential.
            raise ProviderAccessError(
                "The repository was not found, or the platform has no access to it"
            )
        if 300 <= r.status_code < 400:
            raise ProviderError(
                "GitHub reports that the repository moved or was renamed. Connect it again "
                "under its new name."
            )
        if r.status_code >= 400:
            raise ProviderError(f"GitHub refused the request (HTTP {r.status_code})")
        return r

    @staticmethod
    def _base(repo: RepoRef) -> str:
        return f"/repos/{quote(repo.owner)}/{quote(repo.repo)}"

    # ------------------------------------------------------------------ provider interface

    def get_repository(self, repo: RepoRef) -> RepoInfo:
        info = self._get(repo, self._base(repo), "application/vnd.github+json").json()
        return _repo_info(info, self._installation_id)

    def list_branches(self, repo: RepoRef, limit: int = 500) -> list[Branch]:
        out: list[Branch] = []
        for page in range(1, limit // 100 + 1):
            items = self._get(
                repo,
                f"{self._base(repo)}/branches?per_page=100&page={page}",
                "application/vnd.github+json",
            ).json()
            for item in items:
                sha = str((item.get("commit") or {}).get("sha") or "")
                if valid_ref(str(item.get("name", ""))) and _SHA.match(sha):
                    out.append(Branch(str(item["name"]), sha))
            if len(items) < 100:
                break
        return out

    def resolve_commit(self, repo: RepoRef, ref: str | None) -> tuple[str, str]:
        if not ref:
            ref = self.get_repository(repo).default_branch
        elif not valid_ref(ref):
            raise ValidationFailedError("That is not a valid branch, tag or commit name")
        try:
            r = self._get(
                repo,
                f"{self._base(repo)}/commits/{quote(ref, safe='')}",
                "application/vnd.github.sha",
            )
        except ProviderAccessError as exc:
            # A missing branch also answers 404; the caller tells the two apart if it matters.
            raise ProviderError(
                f"The branch {ref} was not found in {repo.full_name}, or the platform has no "
                "access to it"
            ) from exc
        sha = r.text.strip()
        if not _SHA.match(sha):
            raise ProviderError("GitHub did not return a commit for that branch, tag or commit")
        return ref, sha

    def get_commit(self, repo: RepoRef, sha: str) -> CommitInfo:
        if not _SHA.match(sha):
            raise ValidationFailedError("A full commit SHA is required")
        data = self._get(
            repo, f"{self._base(repo)}/commits/{sha}", "application/vnd.github+json"
        ).json()
        when = ((data.get("commit") or {}).get("committer") or {}).get("date")
        try:
            date = datetime.fromisoformat(str(when).replace("Z", "+00:00")) if when else None
        except ValueError:
            date = None
        parents = [str(p.get("sha")) for p in data.get("parents") or [] if p.get("sha")]
        return CommitInfo(sha=sha, date=date, parents=parents)

    def get_tree(self, repo: RepoRef, sha: str) -> Tree:
        if not _SHA.match(sha):
            raise ValidationFailedError("A full commit SHA is required")
        data = self._get(
            repo, f"{self._base(repo)}/git/trees/{sha}?recursive=1", "application/vnd.github+json"
        ).json()
        entries = [
            TreeEntry(path=str(e["path"]), blob_sha=str(e["sha"]), size=int(e.get("size") or 0))
            for e in data.get("tree") or []
            if e.get("type") == "blob" and e.get("mode") != "120000" and e.get("path")
        ]
        return Tree(entries=entries, truncated=bool(data.get("truncated")))

    def get_file(self, repo: RepoRef, sha: str, path: str, max_bytes: int) -> bytes:
        if not _SHA.match(sha):
            raise ValidationFailedError("A full commit SHA is required")
        url = f"{self._api}{self._base(repo)}/contents/{quote(path)}?ref={sha}"

        def once() -> bytes:
            headers = _headers("application/vnd.github.raw+json", self._token(repo))
            with self._http.stream(url, headers) as r:
                self._http.check(r)
                if r.status_code in (401, 403, 404):
                    raise ProviderAccessError("The file was not found, or there is no access")
                if r.status_code >= 300:
                    raise ProviderError(f"GitHub refused the file (HTTP {r.status_code})")
                data = bytearray()
                for chunk in r.iter_bytes():
                    data.extend(chunk)
                    if len(data) > max_bytes:
                        raise ProviderError("The file is larger than the analysis limit")
                return bytes(data)

        return self._http.attempts(once)

    def download_archive(self, repo: RepoRef, sha: str) -> IO[bytes]:
        if not _SHA.match(sha):
            raise ValidationFailedError("A full commit SHA is required")
        token = self._token(repo)
        start = f"{self._api}{self._base(repo)}/tarball/{sha}"
        return self._http.attempts(lambda: self._download_once(start, token))

    def _download_once(self, url: str, token: str | None) -> IO[bytes]:
        for _hop in range(3):
            target = secrets.host_of(url)
            if target is None:
                raise ProviderError("GitHub redirected to an address that is not https")
            if target not in self._download_hosts:
                raise ProviderError(
                    f"GitHub redirected the download to {target}, which is not an allowed "
                    "download host (APP_GITHUB_DOWNLOAD_HOSTS)"
                )
            # A credential goes only to the API host itself.
            send = (
                _headers("application/vnd.github+json", token)
                if target == self._host
                else {"User-Agent": USER_AGENT}
            )
            with self._http.stream(url, send) as r:
                if r.is_redirect:
                    url = r.headers.get("location", "")
                    continue
                self._http.check(r)
                if r.status_code in (401, 403, 404):
                    raise ProviderAccessError("The platform has no access to that repository")
                if r.status_code >= 400:
                    raise ProviderError(f"GitHub refused the download (HTTP {r.status_code})")
                out = tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024)  # noqa: SIM115
                try:
                    size = 0
                    for chunk in r.iter_bytes():
                        size += len(chunk)
                        if size > self._max:
                            raise ProviderError(
                                f"The repository archive is larger than "
                                f"{self._max // (1024 * 1024)} MB"
                            )
                        out.write(chunk)
                except BaseException:
                    out.close()  # the temporary file is deleted on any failure
                    raise
                out.seek(0)
                return out
        raise ProviderError("GitHub redirected too many times")
