"""The GitHub provider and sign-in checks against a mock transport (no network, no database):
App installation tokens, retries and rate limits, trees and files,
and the sign-in check (state, code exchange, installations, token revocation).

Secret-shaped test values are assembled at run time; the App key is generated per test run."""

import json
import time
from collections.abc import Callable
from uuid import uuid4

import httpx2
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.core.config import Settings
from app.core.errors import BusinessRuleError, ForbiddenError, ValidationFailedError
from app.modules.code_sources import github_user
from app.modules.code_sources.github import AppCredentials, GitHubApp, GitHubProvider
from app.modules.code_sources.provider import (
    Credentials,
    InstallationRevokedError,
    ProviderError,
    ProviderRateLimitError,
    RepoRef,
)

SHA = "0123456789abcdef0123456789abcdef01234567"
REPO = RepoRef("acme", "payments")
REPO_JSON = {"id": 42, "full_name": "acme/payments", "private": True, "default_branch": "main"}
Handler = Callable[[httpx2.Request], httpx2.Response]


@pytest.fixture(scope="module")
def rsa_key() -> tuple[str, rsa.RSAPublicKey]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    return pem, key.public_key()


APP = Credentials("app", 7)
_DEFAULT_KEY: list[str] = []


def _default_app() -> AppCredentials:
    if not _DEFAULT_KEY:
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        _DEFAULT_KEY.append(
            key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            ).decode()
        )
    return AppCredentials("12345", _DEFAULT_KEY[0])


def _provider(
    handler: Handler,
    credentials: Credentials = APP,
    *,
    app: AppCredentials | None = None,
    sleeps: list[float] | None = None,
    max_bytes: int = 1024,
) -> GitHubProvider:
    """A provider for App installation 7. Without an explicit `app`, GitHub's installation
    token request is answered here, so `handler` sees only the repository calls."""
    if app is None:
        app, inner = _default_app(), handler

        def handler(request: httpx2.Request) -> httpx2.Response:
            if request.url.path == "/app/installations/7/access_tokens":
                return httpx2.Response(201, json={"token": "inst-token", "expires_at": "x"})
            return inner(request)

    return GitHubProvider(
        "https://api.github.com",
        credentials=credentials,
        timeout_seconds=5,
        max_download_bytes=max_bytes,
        app=app,
        max_retries=2,
        max_wait_seconds=10,
        transport=httpx2.MockTransport(handler),  # type: ignore[arg-type]
        sleep=(sleeps.append if sleeps is not None else lambda _s: None),
    )


# ---------------------------------------------------------------- token and anonymous


def test_an_app_download_follows_githubs_archive_host_without_the_token(
    rsa_key: tuple[str, rsa.RSAPublicKey],
) -> None:
    # codeload.github.com is a download host: it gets no credential, and needs no configuration.
    seen: list[tuple[str, str | None]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append((request.url.host, request.headers.get("authorization")))
        if request.url.host == "codeload.github.com":
            return httpx2.Response(200, content=b"archive-bytes")
        if request.url.path.endswith("/access_tokens"):
            return httpx2.Response(201, json={"token": "inst-token", "expires_at": "x"})
        if request.url.path.endswith(f"/tarball/{SHA}"):
            return httpx2.Response(
                302, headers={"location": "https://codeload.github.com/acme/x?token=short"}
            )
        return httpx2.Response(200, json=REPO_JSON)

    app = AppCredentials("12345", rsa_key[0])
    with (
        _provider(handler, Credentials("app", 7), app=app) as client,
        client.download_archive(REPO, SHA) as archive,
    ):
        assert archive.read() == b"archive-bytes"
    assert seen[-1] == ("codeload.github.com", None)


def test_redirects_to_other_hosts_and_oversized_archives_are_refused() -> None:
    def evil(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(302, headers={"location": "https://evil.example/archive"})

    with (
        _provider(evil, APP) as client,
        pytest.raises(BusinessRuleError, match="evil"),
    ):
        client.download_archive(REPO, SHA)

    def huge(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, content=b"x" * 4096)

    with (
        _provider(huge, APP) as client,
        pytest.raises(BusinessRuleError, match="larger"),
    ):
        client.download_archive(REPO, SHA)


# ---------------------------------------------------------------- GitHub App


def test_app_mints_a_read_only_token_for_one_repository(
    rsa_key: tuple[str, rsa.RSAPublicKey],
) -> None:
    pem, public = rsa_key
    calls: list[tuple[str, str, str | None, bytes]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        auth = request.headers.get("authorization")
        calls.append((request.method, request.url.path, auth, request.content))
        if request.url.path == "/app/installations/7/access_tokens":
            claims = jwt.decode(str(auth).removeprefix("Bearer "), public, algorithms=["RS256"])
            assert claims["iss"] == "12345"
            assert claims["exp"] - claims["iat"] <= 600  # GitHub's ten-minute ceiling
            return httpx2.Response(201, json={"token": "inst-token", "expires_at": "x"})
        assert auth == "Bearer inst-token"
        return httpx2.Response(200, json=REPO_JSON)

    with _provider(handler, Credentials("app", 7), app=AppCredentials("12345", pem)) as client:
        assert client.get_repository(REPO).installation_id == 7
        client.get_repository(REPO)  # the token is reused within this piece of work
    mints = [c for c in calls if c[1].endswith("/access_tokens")]
    assert len(mints) == 1
    assert json.loads(mints[0][3]) == {
        "permissions": {"contents": "read", "metadata": "read"},
        "repositories": ["payments"],
    }


def test_app_refreshes_an_expired_token_once_and_reports_a_removed_installation(
    rsa_key: tuple[str, rsa.RSAPublicKey],
) -> None:
    pem, _public = rsa_key
    minted = iter(["old-token", "new-token"])

    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path.endswith("/access_tokens"):
            return httpx2.Response(201, json={"token": next(minted)})
        if request.headers.get("authorization") == "Bearer old-token":
            return httpx2.Response(401)
        return httpx2.Response(200, json=REPO_JSON)

    with _provider(handler, Credentials("app", 7), app=AppCredentials("1", pem)) as client:
        assert client.get_repository(REPO).github_id == 42

    def gone(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(404)

    with (
        _provider(gone, Credentials("app", 7), app=AppCredentials("1", pem)) as client,
        pytest.raises(InstallationRevokedError),
    ):
        client.get_repository(REPO)


def test_connections_need_the_github_app() -> None:
    with pytest.raises(BusinessRuleError, match="GitHub App is not configured"):
        GitHubProvider(
            "https://api.github.com",
            credentials=APP,
            timeout_seconds=5,
            max_download_bytes=1024,
            app=None,
        )


def test_installation_details_and_repositories(rsa_key: tuple[str, rsa.RSAPublicKey]) -> None:
    pem, _public = rsa_key

    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/app/installations/7":
            return httpx2.Response(
                200,
                json={
                    "id": 7,
                    "account": {"login": "acme", "type": "Organization", "id": 99},
                    "repository_selection": "selected",
                    "permissions": {"contents": "read", "metadata": "read"},
                },
            )
        if request.url.path.endswith("/access_tokens"):
            assert "repositories" not in json.loads(request.content)
            return httpx2.Response(201, json={"token": "t"})
        return httpx2.Response(200, json={"repositories": [REPO_JSON, {"id": 1}]})

    settings = Settings(github_app_id="1")
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("APP_SECRET_GITHUB_APP_KEY", pem.replace("\n", "\\n"))
        with GitHubApp(settings, transport=httpx2.MockTransport(handler)) as app:  # type: ignore[arg-type]
            info = app.installation(7)
            repos = app.repositories(7)
    assert (info.account_login, info.account_type, info.repository_selection) == (
        "acme",
        "Organization",
        "selected",
    )
    assert [r.full_name for r in repos] == ["acme/payments"]  # malformed entries are skipped


# ---------------------------------------------------------------- retries and rate limits


def test_server_errors_and_network_failures_are_retried_with_backoff() -> None:
    answers = iter(
        [httpx2.Response(503), httpx2.Response(502), httpx2.Response(200, json=REPO_JSON)]
    )
    sleeps: list[float] = []
    with _provider(lambda r: next(answers), APP, sleeps=sleeps) as client:
        assert client.get_repository(REPO).github_id == 42
    assert len(sleeps) == 2
    assert sleeps[1] > sleeps[0]

    def broken(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("down", request=request)

    sleeps.clear()
    with (
        _provider(broken, APP, sleeps=sleeps) as client,
        pytest.raises(ProviderError, match="could not be reached"),
    ):
        client.get_repository(REPO)
    assert len(sleeps) == 2


def test_short_rate_limits_are_waited_out_and_long_ones_reported() -> None:
    answers = iter(
        [httpx2.Response(429, headers={"retry-after": "3"}), httpx2.Response(200, json=REPO_JSON)]
    )
    sleeps: list[float] = []
    with _provider(lambda r: next(answers), APP, sleeps=sleeps) as client:
        client.get_repository(REPO)
    assert sleeps == [3.0]

    reset = str(int(time.time()) + 3600)

    def limited(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            403, headers={"x-ratelimit-remaining": "0", "x-ratelimit-reset": reset}
        )

    with (
        _provider(limited, APP) as client,
        pytest.raises(ProviderRateLimitError, match="Try again after"),
    ):
        client.get_repository(REPO)


# ---------------------------------------------------------------- branches, commits, trees, files


def test_branches_commit_tree_and_file() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        path = request.url.path
        if path.endswith("/branches"):
            return httpx2.Response(
                200, json=[{"name": "main", "commit": {"sha": SHA}}, {"name": "../x"}]
            )
        if path.endswith(f"/commits/{SHA}"):
            return httpx2.Response(
                200,
                json={
                    "commit": {"committer": {"date": "2026-12-20T10:00:00Z"}},
                    "parents": [{"sha": "f" * 40}],
                },
            )
        if path.endswith(f"/git/trees/{SHA}"):
            return httpx2.Response(
                200,
                json={
                    "truncated": False,
                    "tree": [
                        {"path": "src/a.py", "type": "blob", "sha": "a" * 40, "size": 10},
                        {"path": "src", "type": "tree", "sha": "b" * 40},
                        {"path": "link", "type": "blob", "mode": "120000", "sha": "c" * 40},
                    ],
                },
            )
        if path.endswith("/contents/src/a.py"):
            assert request.url.params["ref"] == SHA
            return httpx2.Response(200, content=b"x" * 10)
        return httpx2.Response(404)

    with _provider(handler, APP) as client:
        assert [b.name for b in client.list_branches(REPO)] == ["main"]
        commit = client.get_commit(REPO, SHA)
        assert commit.date is not None
        assert commit.date.year == 2026
        assert commit.parents == ["f" * 40]
        tree = client.get_tree(REPO, SHA)
        assert [(e.path, e.size) for e in tree.entries] == [("src/a.py", 10)]  # no links/folders
        assert client.get_file(REPO, SHA, "src/a.py", max_bytes=100) == b"x" * 10
        with pytest.raises(ProviderError, match="larger"):
            client.get_file(REPO, SHA, "src/a.py", max_bytes=5)


# ---------------------------------------------------------------- user checks


def _user_settings(monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.setenv("APP_SECRET_GITHUB_APP_CLIENT_SECRET", "client-" + "secret-value")
    monkeypatch.setenv("APP_SECRET_HOSTS_GITHUB_APP_CLIENT_SECRET", "github.com,api.github.com")
    return Settings(github_app_client_id="Iv1.client", github_app_slug="sdlc-platform")


def _github_oauth(
    *, repo_status: int = 200, repo_id: int = 42, installations: list[int] | None = None
) -> tuple[Handler, list[str]]:
    log: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        log.append(f"{request.method} {request.url.host}{request.url.path}")
        if request.url.path == "/login/oauth/access_token":
            assert b"client_secret=client-secret-value" in request.content
            return httpx2.Response(200, json={"access_token": "user-token"})
        if request.method == "DELETE":
            assert json.loads(request.content) == {"access_token": "user-token"}
            return httpx2.Response(204)
        assert request.headers["authorization"] == "Bearer user-token"
        if request.url.path == "/user":
            return httpx2.Response(200, json={"id": 5, "login": "priya-gh"})
        if request.url.path == "/user/installations":
            ids = installations or []
            return httpx2.Response(200, json={"installations": [{"id": i} for i in ids]})
        return httpx2.Response(repo_status, json={"id": repo_id, "permissions": {"pull": True}})

    return handler, log


def test_installation_check_trusts_only_the_persons_own_installations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _user_settings(monkeypatch)
    actor, project = uuid4(), uuid4()
    url, state = github_user.install_url(settings, actor, project)
    assert url.startswith("https://github.com/apps/sdlc-platform/installations/new?state=")
    handler, _log = _github_oauth(installations=[3, 7])
    assert (
        github_user.verify_installation(
            settings,
            actor,
            project,
            "abc",
            state,
            7,
            transport=httpx2.MockTransport(handler),  # type: ignore[arg-type]
        ).login
        == "priya-gh"
    )
    with pytest.raises(ForbiddenError, match="cannot use"):
        github_user.verify_installation(
            settings,
            actor,
            project,
            "abc",
            state,
            8,
            transport=httpx2.MockTransport(handler),  # type: ignore[arg-type]
        )
    # Signing in without installing: every installation of the App the person can use.
    url, state = github_user.link_url(settings, actor, project)
    assert url.startswith("https://github.com/login/oauth/authorize?")
    verified = github_user.verify_installation(
        settings,
        actor,
        project,
        "abc",
        state,
        None,
        transport=httpx2.MockTransport(handler),  # type: ignore[arg-type]
    )
    assert verified.installation_ids == (3, 7)


def test_states_are_bound_to_person_project_purpose_and_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _user_settings(monkeypatch)
    actor, project = uuid4(), uuid4()
    _url, install_state = github_user.install_url(settings, actor, project)
    handler, log = _github_oauth(installations=[7])
    transport = httpx2.MockTransport(handler)  # type: ignore[arg-type]
    cases = [
        (uuid4(), project, install_state, "someone else"),  # another person
        (actor, uuid4(), install_state, "someone else"),  # another project
        (actor, project, install_state + "x", "could not be checked"),  # tampered
    ]
    for who, where, state, message in cases:
        with pytest.raises(ValidationFailedError, match=message):
            github_user.verify_installation(
                settings, who, where, "abc", state, 7, transport=transport
            )
    monkeypatch.setattr(github_user.time, "time", lambda: 0)
    _url, old = github_user.install_url(settings, actor, project)
    monkeypatch.undo()
    settings = _user_settings(monkeypatch)
    with pytest.raises(ValidationFailedError, match="too long"):
        github_user.verify_installation(
            settings, actor, project, "abc", old, 7, transport=transport
        )
    assert log == []  # nothing reached GitHub for a bad state
