"""Public interface of the audit module. Other modules call ONLY these functions."""

from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.modules.audit import service
from app.shared.actor import Actor


def record_event(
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
) -> None:
    """Append an audit event inside the caller's transaction.

    ``changes`` should hold ``{"field": {"from": old, "to": new}}`` for updates. Never put
    secrets or document contents in an event.
    """
    service.record(
        session,
        actor,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        summary=summary,
        project_id=project_id,
        changes=changes,
        metadata=metadata,
    )


def diff(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """Field-level changes between two plain dicts (for ``changes``)."""
    return {
        key: {"from": before.get(key), "to": after.get(key)}
        for key in sorted(set(before) | set(after))
        if before.get(key) != after.get(key)
    }
