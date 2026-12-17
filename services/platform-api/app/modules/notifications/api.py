from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status

from app.core.config import Settings, get_settings
from app.modules.identity import contracts as identity
from app.modules.identity.contracts import CurrentActor, Permission
from app.modules.notifications import service
from app.modules.notifications.schemas import NotificationOut, NotificationPage
from app.shared.db.session import DbSession
from app.shared.pagination import Paging

router = APIRouter(tags=["notifications"])


@router.get("/me/notifications")
def my_notifications(
    actor: CurrentActor, session: DbSession, paging: Paging, unread_only: bool = False
) -> NotificationPage:
    rows, total, unread = service.list_for(
        session, actor.id, unread_only=unread_only, limit=paging.limit, offset=paging.offset
    )
    return NotificationPage(
        items=[NotificationOut.model_validate(n) for n in rows],
        total=total,
        unread=unread,
        limit=paging.limit,
        offset=paging.offset,
    )


@router.post("/me/notifications/{notification_id}/read", status_code=status.HTTP_204_NO_CONTENT)
def mark_read(notification_id: UUID, actor: CurrentActor, session: DbSession) -> None:
    service.mark_read(session, actor, notification_id)


@router.post("/me/notifications/read-all", status_code=status.HTTP_204_NO_CONTENT)
def mark_all_read(actor: CurrentActor, session: DbSession) -> None:
    service.mark_read(session, actor, None)


@router.post("/admin/notifications/dispatch")
def dispatch(
    actor: CurrentActor, session: DbSession, settings: Annotated[Settings, Depends(get_settings)]
) -> dict[str, int]:
    """Deliver pending e-mails now (normally run on a schedule)."""
    identity.require(session, actor, Permission.PLATFORM_ADMIN)
    return service.dispatch_pending(session, settings)
