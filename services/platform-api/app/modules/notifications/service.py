from collections.abc import Iterable
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import NotFoundError
from app.modules.identity import contracts as identity
from app.modules.notifications.email import send_email
from app.modules.notifications.models import Notification
from app.shared.actor import Actor

MAX_EMAIL_ATTEMPTS = 3


def notify(
    session: Session,
    actor: Actor,
    recipient_ids: Iterable[UUID],
    *,
    kind: str,
    title: str,
    body: str | None = None,
    link: str | None = None,
    project_id: UUID | None = None,
    entity_type: str | None = None,
    entity_id: UUID | None = None,
    dedupe_key: str | None = None,
) -> int:
    """Create one notification per recipient (never to the actor themself). With a
    ``dedupe_key`` a recipient gets that notification at most once."""
    created = 0
    for rid in {r for r in recipient_ids if r != actor.id}:
        stmt = insert(Notification).values(
            recipient_id=rid,
            project_id=project_id,
            kind=kind,
            title=title[:200],
            body=body,
            link=link,
            entity_type=entity_type,
            entity_id=entity_id,
            dedupe_key=dedupe_key,
            created_by=actor.id,
        )
        if dedupe_key:
            stmt = stmt.on_conflict_do_nothing(
                index_elements=["recipient_id", "dedupe_key"],
                index_where=Notification.dedupe_key.is_not(None),
            )
        result = session.execute(stmt)
        created += getattr(result, "rowcount", 0) or 0
    session.flush()
    return created


def list_for(
    session: Session, user_id: UUID, *, unread_only: bool, limit: int, offset: int
) -> tuple[list[Notification], int, int]:
    base = select(Notification).where(Notification.recipient_id == user_id)
    if unread_only:
        base = base.where(Notification.read_at.is_(None))
    total = session.scalar(select(func.count()).select_from(base.subquery())) or 0
    unread = (
        session.scalar(
            select(func.count())
            .select_from(Notification)
            .where(Notification.recipient_id == user_id, Notification.read_at.is_(None))
        )
        or 0
    )
    rows = session.scalars(
        base.order_by(Notification.created_at.desc()).limit(limit).offset(offset)
    ).all()
    return list(rows), total, unread


def mark_read(session: Session, actor: Actor, notification_id: UUID | None) -> None:
    stmt = (
        update(Notification)
        .where(Notification.recipient_id == actor.id, Notification.read_at.is_(None))
        .values(read_at=datetime.now(UTC))
    )
    if notification_id is not None:
        if session.get(Notification, notification_id) is None:
            raise NotFoundError("Notification not found")
        stmt = stmt.where(Notification.id == notification_id)
    session.execute(stmt)


def dispatch_pending(session: Session, settings: Settings, limit: int = 200) -> dict[str, int]:
    """Deliver pending e-mails. Safe to run repeatedly (cron, admin endpoint or CLI)."""
    rows = session.scalars(
        select(Notification)
        .where(Notification.email_status == "pending")
        .order_by(Notification.created_at)
        .limit(limit)
        .with_for_update(skip_locked=True)
    ).all()
    users = identity.get_users(session, [n.recipient_id for n in rows])
    result = {"sent": 0, "skipped": 0, "failed": 0}
    for n in rows:
        user = users.get(n.recipient_id)
        if user is None or not user.is_active or settings.email_mode == "off":
            n.email_status = "skipped"
            result["skipped"] += 1
            continue
        n.email_attempts += 1
        try:
            send_email(settings, user.email, n.title, _absolute(settings, n.link))
        except Exception:
            n.email_status = "failed" if n.email_attempts >= MAX_EMAIL_ATTEMPTS else "pending"
            result["failed"] += 1
            continue
        n.email_status, n.emailed_at = "sent", datetime.now(UTC)
        result["sent"] += 1
    session.flush()
    return result


def _absolute(settings: Settings, link: str | None) -> str | None:
    if link is None:
        return None
    return settings.public_app_url.rstrip("/") + link if link.startswith("/") else link
