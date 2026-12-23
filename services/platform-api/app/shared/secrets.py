"""Secret resolution. The database stores only a *reference* (e.g. ``AI_ANTHROPIC``); the value
comes from the environment variable ``APP_SECRET_<REF>``, which a secrets manager (Vault, AWS
Secrets Manager, Azure Key Vault ...) injects at runtime. Values never reach the database, logs,
audit events or the browser.

A secret is only ever sent to the hosts the deployment allows for it, listed in
``APP_SECRET_HOSTS_<REF>`` (comma-separated host names, e.g. ``api.anthropic.com``). That list
is set where the secret is set, never through the application, so nobody who can edit settings
in the app can point a stored key at another server."""

import os
import re
from functools import cache
from urllib.parse import urlsplit

from dotenv import dotenv_values

from app.core.errors import BusinessRuleError

REF_PATTERN = re.compile(r"^[A-Z][A-Z0-9_]{1,39}$")


@cache
def _local_dotenv() -> dict[str, str]:
    """Local development only: ``APP_SECRET_*`` lines from services/platform-api/.env (git-ignored).
    Outside APP_ENV=local, secrets come only from real environment variables, injected by the
    secrets manager. Read once; restart the API after editing .env."""
    if os.environ.get("APP_SECRETS_FROM_DOTENV", "true").lower() == "false":
        return {}
    values = dotenv_values(".env")
    env = os.environ.get("APP_ENV") or values.get("APP_ENV") or "local"
    if env != "local":
        return {}
    return {k: v for k, v in values.items() if k.startswith("APP_SECRET_") and v}


def _env(name: str) -> str | None:
    return os.environ.get(name) or _local_dotenv().get(name)


def valid_ref(ref: str) -> bool:
    return bool(REF_PATTERN.match(ref))


def is_configured(ref: str | None) -> bool:
    return bool(ref and valid_ref(ref) and _env(f"APP_SECRET_{ref}"))


def allowed_hosts(ref: str | None) -> list[str]:
    """Hosts this secret may be sent to, as configured on the server (empty: nowhere)."""
    if not ref or not valid_ref(ref):
        return []
    raw = _env(f"APP_SECRET_HOSTS_{ref}") or ""
    return sorted({h.strip().lower() for h in raw.split(",") if h.strip()})


def host_of(url: str | None) -> str | None:
    """The host of an https URL without credentials, or None if the URL is not acceptable."""
    if not url:
        return None
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        return None
    if parts.port not in (None, 443):
        return None
    return parts.hostname.lower()


def may_send(ref: str | None, url: str | None) -> bool:
    host = host_of(url)
    return bool(host and host in allowed_hosts(ref))


def resolve_for(ref: str | None, url: str | None) -> str:
    """The secret's value, but only for a request to a host the deployment allows for it."""
    if not ref or not valid_ref(ref):
        raise BusinessRuleError("The integration has no valid secret reference")
    host = host_of(url)
    if host is None:
        raise BusinessRuleError("The target address must be https, port 443, without credentials")
    if host not in allowed_hosts(ref):
        raise BusinessRuleError(
            f"APP_SECRET_{ref} may not be sent to {host}. The server allows it only for: "
            f"{', '.join(allowed_hosts(ref)) or 'no hosts'} (APP_SECRET_HOSTS_{ref})."
        )
    value = _env(f"APP_SECRET_{ref}")
    if not value:
        raise BusinessRuleError(f"Secret APP_SECRET_{ref} is not configured on the server")
    return value


def resolve_local(ref: str) -> str:
    """A secret used only inside this process and never sent anywhere (e.g. a private key that
    signs tokens). Secrets that travel over the network use resolve_for and its host allow-list."""
    if not valid_ref(ref):
        raise BusinessRuleError("The integration has no valid secret reference")
    value = _env(f"APP_SECRET_{ref}")
    if not value:
        raise BusinessRuleError(f"Secret APP_SECRET_{ref} is not configured on the server")
    return value
