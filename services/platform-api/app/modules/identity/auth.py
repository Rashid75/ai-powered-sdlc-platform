"""Authentication: resolves the Actor for a request.

- ``local`` mode (APP_ENV local/test only): the frontend's developer user switcher sends
  ``X-Dev-User: <email>`` of a seeded synthetic user. ``X-Dev-MFA: false`` simulates a session
  without MFA, to exercise approval rules.
- ``oidc`` mode: ``Authorization: Bearer <JWT>`` issued by the organisation's IdP, verified
  against its JWKS (signature, issuer, audience, expiry). MFA is read from the ``amr`` claim.
  Users must be provisioned by an administrator first (no self-registration); the first login
  links the IdP subject to the user with the same verified email.
"""

from functools import lru_cache
from typing import Any

import jwt
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import ForbiddenError, UnauthorizedError
from app.modules.identity import repository
from app.modules.identity.models import User
from app.shared.actor import Actor, AuthMethod

DEV_USER_HEADER = "X-Dev-User"
DEV_MFA_HEADER = "X-Dev-MFA"
DEFAULT_DEV_USER = "admin@example.test"


def to_actor(user: User, *, mfa: bool, method: AuthMethod) -> Actor:
    return Actor(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        roles=frozenset(user.global_roles),
        mfa_verified=mfa,
        auth_method=method,
    )


def authenticate_local(session: Session, headers: dict[str, str]) -> Actor:
    email = headers.get(DEV_USER_HEADER.lower()) or DEFAULT_DEV_USER
    user = repository.get_user_by_email(session, email)
    if user is None:
        raise UnauthorizedError(
            "Unknown development user. Load demo data with: uv run python -m app.scripts.seed_demo"
        )
    if not user.is_active:
        raise ForbiddenError("This user account is deactivated")
    mfa = headers.get(DEV_MFA_HEADER.lower(), "true").lower() != "false"
    return to_actor(user, mfa=mfa, method="local_dev")


@lru_cache(maxsize=4)
def _jwks_client(url: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(url, cache_keys=True, lifespan=3600, timeout=5)


def decode_token(token: str, settings: Settings, key: Any | None = None) -> dict[str, Any]:
    try:
        signing_key = (
            key
            if key is not None
            else _jwks_client(settings.oidc_jwks_url).get_signing_key_from_jwt(token).key
        )
        claims: dict[str, Any] = jwt.decode(
            token,
            signing_key,
            algorithms=list(settings.oidc_algorithms),
            audience=settings.oidc_audience,
            issuer=settings.oidc_issuer,
            options={"require": ["exp", "iat", "iss", "aud", "sub"]},
            leeway=30,
        )
    except jwt.PyJWTError as exc:
        raise UnauthorizedError("Invalid or expired access token") from exc
    return claims


def authenticate_oidc(
    session: Session, headers: dict[str, str], settings: Settings, key: Any | None = None
) -> Actor:
    authorization = headers.get("authorization", "")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise UnauthorizedError("Bearer token required")
    claims = decode_token(token, settings, key)
    issuer, subject = str(claims["iss"]), str(claims["sub"])

    user = repository.get_user_by_subject(session, issuer, subject)
    if user is None:
        email = claims.get("email")
        if not email or claims.get("email_verified") is not True:
            raise ForbiddenError("No platform account is linked to this identity")
        user = repository.get_user_by_email(session, str(email))
        if user is None or user.external_subject is not None:
            raise ForbiddenError("No platform account is linked to this identity")
        user.external_issuer, user.external_subject = issuer, subject
        session.flush()
    if not user.is_active:
        raise ForbiddenError("This user account is deactivated")

    amr = claims.get("amr") or []
    mfa = isinstance(amr, list) and any(v in settings.oidc_mfa_amr_values for v in amr)
    return to_actor(user, mfa=mfa, method="oidc")


def authenticate(session: Session, headers: dict[str, str], settings: Settings) -> Actor:
    if settings.auth_mode == "local":
        if settings.env not in {"local", "test"}:  # defence in depth; Settings also enforces it
            raise UnauthorizedError("Authentication is not configured for this environment")
        return authenticate_local(session, headers)
    return authenticate_oidc(session, headers, settings)
