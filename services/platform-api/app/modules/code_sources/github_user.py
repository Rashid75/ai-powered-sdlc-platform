"""Checking, through a GitHub sign-in, which installations of the platform's GitHub App a person
may use, before they are linked to a project.

The App may be installed on accounts a given project manager cannot use. The person signs in to
GitHub through the App's OAuth flow (in a popup), either while installing the App or on its own.
The server then:

1. checks the ``state``: a short-lived token signed by the server and bound to this person and
   project, so a sign-in cannot be replayed by someone else or for another project;
2. exchanges the one-time ``code`` for a user token;
3. asks GitHub, as that user, for the App installations they can use;
4. revokes the user token straight away. It is never stored or logged.

Only the person's GitHub login and numeric id are kept, in the audit event, as evidence of the
check. The client secret (``APP_SECRET_GITHUB_APP_CLIENT_SECRET``) is sent only to the hosts in
``APP_SECRET_HOSTS_GITHUB_APP_CLIENT_SECRET`` (the web host and the API host)."""

import hashlib
import logging
import re
import secrets as std_secrets
import time
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import quote, urlencode
from uuid import UUID

import httpx2
import jwt

from app.core.config import Settings
from app.core.errors import BusinessRuleError, ForbiddenError, ValidationFailedError
from app.modules.code_sources.github import GitHubHttp, _headers
from app.shared import secrets

logger = logging.getLogger(__name__)

CLIENT_SECRET_REF = "GITHUB_APP_CLIENT_SECRET"  # noqa: S105 - the name of the env var
STATE_AUDIENCE = "github-user-check"
STATE_TTL_SECONDS = 600
_CODE = re.compile(r"^[A-Za-z0-9_-]{1,100}$")


@dataclass(frozen=True)
class VerifiedUser:
    github_user_id: int
    login: str
    # For an installation check: the App installations this person may use (all of them when no
    # particular installation was asked for, else just that one).
    installation_ids: tuple[int, ...] = ()


# (settings, actor id, project id, code, state, installation id or None for "any of theirs")
# -> who signed in, and which installations they may use
InstallationVerifier = Callable[[Settings, UUID, UUID, str, str, int | None], VerifiedUser]


def available(settings: Settings) -> bool:
    return bool(settings.github_app_client_id and secrets.is_configured(CLIENT_SECRET_REF))


def callback_url(settings: Settings) -> str:
    return f"{settings.public_app_url.rstrip('/')}/github/callback"


def _token_url(settings: Settings) -> str:
    return f"https://{settings.github_web_host}/login/oauth/access_token"


def _state_key(settings: Settings) -> bytes:
    """A key derived from the client secret, used only to sign states (never sent anywhere)."""
    secret = secrets.resolve_for(CLIENT_SECRET_REF, _token_url(settings))
    return hashlib.sha256(b"github-user-check-state\0" + secret.encode()).digest()


def _require_available(settings: Settings) -> None:
    if not available(settings):
        raise BusinessRuleError(
            "Checking GitHub access is not configured on the server. An administrator must set "
            "APP_GITHUB_APP_CLIENT_ID and APP_SECRET_GITHUB_APP_CLIENT_SECRET."
        )


def _make_state(settings: Settings, actor_id: UUID, project_id: UUID, purpose: str) -> str:
    now = int(time.time())
    return jwt.encode(
        {
            "aud": STATE_AUDIENCE,
            "sub": str(actor_id),
            "prj": str(project_id),
            "pur": purpose,
            "iat": now,
            "exp": now + STATE_TTL_SECONDS,
            "nonce": std_secrets.token_urlsafe(16),
        },
        _state_key(settings),
        algorithm="HS256",
    )


def install_url(settings: Settings, actor_id: UUID, project_id: UUID) -> tuple[str, str]:
    """(URL to install the App and choose an account and repositories on GitHub, state). GitHub
    returns to the callback with the installation id and, because the App requests user
    authorisation during installation, a one-time code that proves who installed it."""
    _require_available(settings)
    if not settings.github_app_slug:
        raise BusinessRuleError(
            "The GitHub App is not fully configured on the server (APP_GITHUB_APP_SLUG)"
        )
    state = _make_state(settings, actor_id, project_id, "install")
    query = urlencode({"state": state})
    slug = quote(settings.github_app_slug)
    return f"https://{settings.github_web_host}/apps/{slug}/installations/new?{query}", state


def link_url(settings: Settings, actor_id: UUID, project_id: UUID) -> tuple[str, str]:
    """(GitHub sign-in URL, state) to link installations of the App that already exist. GitHub
    returns only a one-time code; the server then asks GitHub which installations this person may
    use. Nothing changes on GitHub, so this works when the App is already installed (where
    GitHub's install page offers only "Update access")."""
    return _sign_in_url(settings, actor_id, project_id, "install")


def _sign_in_url(
    settings: Settings, actor_id: UUID, project_id: UUID, purpose: str
) -> tuple[str, str]:
    _require_available(settings)
    state = _make_state(settings, actor_id, project_id, purpose)
    query = urlencode(
        {
            "client_id": settings.github_app_client_id,
            "redirect_uri": callback_url(settings),
            "state": state,
            "allow_signup": "false",
        }
    )
    return f"https://{settings.github_web_host}/login/oauth/authorize?{query}", state


def _check_state(
    settings: Settings, state: str, actor_id: UUID, project_id: UUID, purpose: str
) -> None:
    try:
        claims = jwt.decode(
            state, _state_key(settings), algorithms=["HS256"], audience=STATE_AUDIENCE
        )
    except jwt.ExpiredSignatureError as exc:
        raise ValidationFailedError("The GitHub sign-in took too long. Try again.") from exc
    except jwt.PyJWTError as exc:
        raise ValidationFailedError("The GitHub sign-in could not be checked. Try again.") from exc
    if (
        claims.get("sub") != str(actor_id)
        or claims.get("prj") != str(project_id)
        or claims.get("pur") != purpose
    ):
        raise ValidationFailedError(
            "That GitHub sign-in was started by someone else, or for another project. Try again."
        )


def _with_user(
    settings: Settings,
    actor_id: UUID,
    project_id: UUID,
    code: str,
    state: str,
    purpose: str,
    check: Callable[[GitHubHttp, str, str], VerifiedUser],
    transport: httpx2.BaseTransport | None,
) -> VerifiedUser:
    """Check the state, exchange the code for a user token, run `check` with it, then revoke
    the token whatever happened."""
    _require_available(settings)
    if not _CODE.match(code):
        raise ValidationFailedError("The GitHub sign-in code is not valid")
    _check_state(settings, state, actor_id, project_id, purpose)
    api = settings.github_api_url.rstrip("/")
    client_id = settings.github_app_client_id
    http = GitHubHttp(
        timeout_seconds=settings.github_timeout_seconds,
        max_retries=settings.github_max_retries,
        max_wait_seconds=settings.github_max_retry_wait_seconds,
        transport=transport,
    )
    try:
        r = http.request(
            "POST",
            _token_url(settings),
            headers={"Accept": "application/json", "User-Agent": "ai-sdlc-platform"},
            data={
                "client_id": client_id,
                "client_secret": secrets.resolve_for(CLIENT_SECRET_REF, _token_url(settings)),
                "code": code,
                "redirect_uri": callback_url(settings),
            },
        )
        token = r.json().get("access_token") if r.status_code == 200 else None
        if not isinstance(token, str) or not token:
            raise ValidationFailedError("GitHub did not accept the sign-in. Try again.")
        try:
            return check(http, api, token)
        finally:
            _revoke(http, api, client_id, token)
    finally:
        http.close()


def _user(http: GitHubHttp, api: str, token: str) -> VerifiedUser:
    r = http.request("GET", f"{api}/user", headers=_headers("application/vnd.github+json", token))
    if r.status_code != 200:
        raise ValidationFailedError("GitHub did not accept the sign-in. Try again.")
    user = r.json()
    return VerifiedUser(int(user.get("id") or 0), str(user.get("login") or "?")[:100])


def verify_installation(
    settings: Settings,
    actor_id: UUID,
    project_id: UUID,
    code: str,
    state: str,
    installation_id: int | None,
    *,
    transport: httpx2.BaseTransport | None = None,
) -> VerifiedUser:
    """Which installations of the App the person can use on GitHub. With an installation id
    (from the install callback, never trusted on its own) it must be one of them; without one,
    all of them are returned (possibly none)."""

    def check(http: GitHubHttp, api: str, token: str) -> VerifiedUser:
        user = _user(http, api, token)
        headers = _headers("application/vnd.github+json", token)
        # A user token of the App lists only installations of this App that the person can use.
        ids: list[int] = []
        for page in range(1, 11):
            r = http.request(
                "GET", f"{api}/user/installations?per_page=100&page={page}", headers=headers
            )
            if r.status_code != 200:
                break
            items = r.json().get("installations") or []
            ids += [int(i.get("id") or 0) for i in items if int(i.get("id") or 0) > 0]
            if len(items) < 100:
                break
        if installation_id is None:
            return VerifiedUser(user.github_user_id, user.login, tuple(ids))
        if installation_id in ids:
            return VerifiedUser(user.github_user_id, user.login, (installation_id,))
        raise ForbiddenError(
            f"Your GitHub account ({user.login}) cannot use that GitHub App installation."
        )

    return _with_user(settings, actor_id, project_id, code, state, "install", check, transport)


def _revoke(http: GitHubHttp, api: str, client_id: str, token: str) -> None:
    """Revoke the user token now; it was needed for this one check only."""
    url = f"{api}/applications/{quote(client_id)}/token"
    try:
        r = http.request(
            "DELETE",
            url,
            headers={"Accept": "application/vnd.github+json", "User-Agent": "ai-sdlc-platform"},
            json={"access_token": token},
            auth=(client_id, secrets.resolve_for(CLIENT_SECRET_REF, url)),
        )
        if r.status_code not in (204, 404):
            logger.warning("github_user_token_not_revoked", extra={"status": r.status_code})
    except Exception as exc:
        logger.warning("github_user_token_not_revoked", extra={"reason": type(exc).__name__})
