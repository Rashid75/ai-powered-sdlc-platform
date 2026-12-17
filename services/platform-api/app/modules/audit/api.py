from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from app.core.errors import ForbiddenError
from app.modules.audit import service
from app.modules.audit.schemas import AuditEventOut, ChainVerification
from app.modules.identity.contracts import CurrentActor, Permission, has_permission, require
from app.shared.db.session import DbSession
from app.shared.pagination import Page, Paging

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("/events")
def list_events(
    actor: CurrentActor,
    session: DbSession,
    paging: Paging,
    project_id: UUID | None = None,
    entity_type: Annotated[str | None, Query(max_length=60)] = None,
    entity_id: UUID | None = None,
    actor_id: UUID | None = None,
    action: Annotated[str | None, Query(max_length=80)] = None,
) -> Page[AuditEventOut]:
    """Platform-wide for auditors/administrators; project-scoped for project managers and
    compliance officers of that project."""
    platform_auditor = has_permission(session, actor, Permission.AUDIT_VIEW)
    project_auditor = project_id is not None and has_permission(
        session, actor, Permission.PROJECT_AUDIT_VIEW, project_id
    )
    if not (platform_auditor or project_auditor):
        raise ForbiddenError("Missing permission: audit.view")
    rows, total = service.list_events(
        session,
        project_id=project_id,
        project_ids=None,
        entity_type=entity_type,
        entity_id=entity_id,
        actor_id=actor_id,
        action=action,
        limit=paging.limit,
        offset=paging.offset,
    )
    return Page(
        items=[AuditEventOut.model_validate(r) for r in rows],
        total=total,
        limit=paging.limit,
        offset=paging.offset,
    )


@router.get("/verify")
def verify(actor: CurrentActor, session: DbSession) -> ChainVerification:
    """Recompute the hash chain to detect any tampering."""
    require(session, actor, Permission.AUDIT_VIEW)
    valid, count, broken = service.verify_chain(session)
    return ChainVerification(valid=valid, events_checked=count, first_broken_sequence=broken)
