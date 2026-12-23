"""GitHub App webhooks: GitHub tells the platform about new commits and about installations that
were removed, suspended or had repositories taken away.

Every delivery must carry a valid ``X-Hub-Signature-256`` (HMAC-SHA256 of the raw body with the
webhook secret, APP_SECRET_GITHUB_WEBHOOK_SECRET) and is handled once per ``X-GitHub-Delivery``.
Without a configured secret the endpoint refuses everything. The payload is untrusted: only ids,
names and commit ids are read from it, and it is never stored.

What a delivery may do is deliberately small:
- push: mark the analysis of matching repositories (same GitHub id and tracked branch) out of date.
  Nothing is analysed automatically; a person decides when to analyse.
- installation deleted or suspended: links to it and repositories reached through it lose access.
- installation_repositories removed: those repositories lose access.
Webhooks are a speed-up, not the source of truth: "Check for updates" and every analysis look at
GitHub directly, so a missed delivery only delays the out-of-date marker."""

import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, UnauthorizedError, ValidationFailedError
from app.modules.audit.contracts import record_event
from app.modules.code_sources import installations
from app.modules.code_sources.github import valid_ref
from app.modules.code_sources.models import Repository, WebhookDelivery
from app.shared import secrets
from app.shared.actor import SYSTEM_ACTOR

SECRET_REF = "GITHUB_WEBHOOK_SECRET"  # noqa: S105 - the name of the secret, not its value
MAX_BODY_BYTES = 5 * 1024 * 1024
KEEP_DELIVERIES = timedelta(days=30)
_SHA = frozenset("0123456789abcdef")


def configured() -> bool:
    return secrets.is_configured(SECRET_REF)


def verify(body: bytes, signature: str | None) -> None:
    if not configured():
        raise NotFoundError("Webhooks are not configured on this server")
    if not signature or not signature.startswith("sha256="):
        raise UnauthorizedError("The webhook signature is missing")
    key = secrets.resolve_local(SECRET_REF).encode()
    expected = "sha256=" + hmac.new(key, body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise UnauthorizedError("The webhook signature does not match")


def first_delivery(session: Session, delivery_id: str, event: str) -> bool:
    """Record the delivery; False when it was already handled (a replay or a retry)."""
    if not delivery_id or len(delivery_id) > 64:
        raise ValidationFailedError("The webhook delivery id is missing")
    stmt = (
        insert(WebhookDelivery)
        .values(delivery_id=delivery_id, event=event[:40])
        .on_conflict_do_nothing(index_elements=["delivery_id"])
        .returning(WebhookDelivery.delivery_id)
    )
    return session.execute(stmt).scalar() is not None


def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def handle(session: Session, event: str, payload: dict[str, Any]) -> tuple[bool, str]:
    if event == "ping":
        return True, "pong"
    if event == "push":
        return _push(session, payload)
    if event == "installation":
        installation_id = _int((payload.get("installation") or {}).get("id"))
        action = payload.get("action")
        if installation_id and action in ("deleted", "suspend"):
            installations.mark_revoked(
                session, SYSTEM_ACTOR, installation_id, f"GitHub reported installation {action}"
            )
            return True, f"installation {action}"
        return False, "no change needed"
    if event == "installation_repositories" and payload.get("action") == "removed":
        installation_id = _int((payload.get("installation") or {}).get("id"))
        removed = {
            _int(r.get("id"))
            for r in payload.get("repositories_removed") or []
            if isinstance(r, dict)
        } - {None}
        if installation_id and removed:
            n = _lose(session, installation_id, removed)
            return True, f"{n} repositories lost access"
        return False, "no change needed"
    return False, "event not used"


def _push(session: Session, payload: dict[str, Any]) -> tuple[bool, str]:
    github_id = _int((payload.get("repository") or {}).get("id"))
    ref = payload.get("ref")
    after = payload.get("after")
    if not github_id or not isinstance(ref, str) or not ref.startswith("refs/heads/"):
        return False, "not a branch push"
    branch = ref.removeprefix("refs/heads/")
    if not valid_ref(branch) or not isinstance(after, str) or len(after) != 40:
        return False, "not a branch push"
    if not set(after) <= _SHA or after == "0" * 40:  # branch deleted
        return False, "branch deleted"
    marked = 0
    for repo in session.scalars(
        select(Repository).where(
            Repository.github_id == github_id,
            Repository.tracked_branch == branch,
            Repository.status == "connected",
        )
    ):
        if repo.latest_commit_sha == after:
            continue
        repo.latest_commit_sha, repo.last_checked_at = after, datetime.now(UTC)
        marked += 1
        record_event(
            session,
            SYSTEM_ACTOR,
            action="code_repository.new_commit",
            entity_type="code_repository",
            entity_id=repo.id,
            project_id=repo.project_id,
            summary=f"New commit {after[:7]} on {repo.full_name} ({branch}): analysis out of date",
            metadata={"commit_sha": after, "branch": branch, "source": "webhook"},
        )
    session.flush()
    return marked > 0, f"{marked} repositories marked out of date"


def _lose(session: Session, installation_id: int, github_ids: set[int | None]) -> int:
    n = 0
    for repo in session.scalars(
        select(Repository).where(
            Repository.installation_id == installation_id,
            Repository.github_id.in_([i for i in github_ids if i]),
            Repository.auth_method == "app",
            Repository.status == "connected",
        )
    ):
        repo.status = "access_revoked"
        n += 1
        record_event(
            session,
            SYSTEM_ACTOR,
            action="code_repository.access_revoked",
            entity_type="code_repository",
            entity_id=repo.id,
            project_id=repo.project_id,
            summary=f"The platform lost access to {repo.full_name}",
            metadata={
                "full_name": repo.full_name,
                "github_id": repo.github_id,
                "reason": "Removed from the GitHub App installation",
                "source": "webhook",
            },
        )
    session.flush()
    return n


def receive(
    session: Session, body: bytes, event: str, delivery_id: str, signature: str | None
) -> tuple[bool, str]:
    """Verify, de-duplicate and handle one delivery."""
    verify(body, signature)
    try:
        payload: Any = json.loads(body)
    except ValueError:
        raise ValidationFailedError("The webhook payload is not JSON") from None
    if not isinstance(payload, dict):
        raise ValidationFailedError("The webhook payload is not an object")
    if not first_delivery(session, delivery_id, event):
        return False, "already handled"
    # GitHub retries a delivery for up to a few days; older ids are no longer needed.
    session.execute(
        delete(WebhookDelivery).where(
            WebhookDelivery.received_at < datetime.now(UTC) - KEEP_DELIVERIES
        )
    )
    return handle(session, event, payload)
