"""Writing and verifying audit events."""

import hashlib
import json
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.logging import request_id_var
from app.modules.audit.models import AuditEvent
from app.shared.actor import Actor

GENESIS_HASH = "0" * 64
_CHAIN_LOCK = "audit-chain"


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def _compute_hash(prev_hash: str, content: dict[str, Any]) -> str:
    return hashlib.sha256(f"{prev_hash}|{_canonical(content)}".encode()).hexdigest()


def _content(event: AuditEvent) -> dict[str, Any]:
    return {
        "sequence": event.sequence,
        "occurred_at": event.occurred_at.astimezone(UTC).isoformat(),
        "actor_id": str(event.actor_id),
        "action": event.action,
        "entity_type": event.entity_type,
        "entity_id": str(event.entity_id) if event.entity_id else None,
        "project_id": str(event.project_id) if event.project_id else None,
        "summary": event.summary,
        "changes": event.changes,
        "metadata": event.event_metadata,
    }


def record(
    session: Session,
    actor: Actor,
    *,
    action: str,
    entity_type: str,
    entity_id: UUID | None,
    summary: str,
    project_id: UUID | None = None,
    changes: dict[str, Any] | None = None,
    metadata: dict[str, Any] | None = None,
) -> AuditEvent:
    """Append an event in the caller's transaction (it is rolled back with the change)."""
    # Serialise appends so sequence numbers and the hash chain stay linear.
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": _CHAIN_LOCK}
    )
    last = session.execute(
        select(AuditEvent.sequence, AuditEvent.hash).order_by(AuditEvent.sequence.desc()).limit(1)
    ).first()
    sequence = (last[0] + 1) if last else 1
    prev_hash = last[1] if last else GENESIS_HASH
    event = AuditEvent(
        sequence=sequence,
        occurred_at=datetime.now(UTC),
        actor_id=actor.id,
        actor_name=actor.display_name,
        auth_method=actor.auth_method,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        project_id=project_id,
        request_id=request_id_var.get(),
        summary=summary[:300],
        changes=json.loads(_canonical(changes)) if changes is not None else None,
        event_metadata=json.loads(_canonical(metadata)) if metadata is not None else None,
        prev_hash=prev_hash,
        hash="",
    )
    event.hash = _compute_hash(prev_hash, _content(event))
    session.add(event)
    session.flush()
    return event


def list_events(
    session: Session,
    *,
    project_id: UUID | None,
    project_ids: Sequence[UUID] | None,
    entity_type: str | None,
    entity_id: UUID | None,
    actor_id: UUID | None,
    action: str | None,
    limit: int,
    offset: int,
) -> tuple[Sequence[AuditEvent], int]:
    stmt = select(AuditEvent)
    if project_id is not None:
        stmt = stmt.where(AuditEvent.project_id == project_id)
    if project_ids is not None:
        stmt = stmt.where(AuditEvent.project_id.in_(list(project_ids)))
    if entity_type:
        stmt = stmt.where(AuditEvent.entity_type == entity_type)
    if entity_id is not None:
        stmt = stmt.where(AuditEvent.entity_id == entity_id)
    if actor_id is not None:
        stmt = stmt.where(AuditEvent.actor_id == actor_id)
    if action:
        stmt = stmt.where(AuditEvent.action == action)
    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = session.scalars(
        stmt.order_by(AuditEvent.sequence.desc()).limit(limit).offset(offset)
    ).all()
    return rows, total


def verify_chain(session: Session) -> tuple[bool, int, int | None]:
    prev = GENESIS_HASH
    count = 0
    expected_sequence = 1
    for event in session.scalars(select(AuditEvent).order_by(AuditEvent.sequence)).yield_per(500):
        count += 1
        if (
            event.sequence != expected_sequence
            or event.prev_hash != prev
            or _compute_hash(prev, _content(event)) != event.hash
        ):
            return False, count, event.sequence
        prev = event.hash
        expected_sequence += 1
    return True, count, None
