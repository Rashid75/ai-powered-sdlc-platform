from uuid import UUID

from fastapi import APIRouter, Response

from app.modules.exports import service
from app.modules.exports.schemas import ExportIn
from app.modules.identity.contracts import CurrentActor
from app.shared.db.session import DbSession

router = APIRouter(tags=["exports"])


@router.post("/projects/{project_id}/exports", response_class=Response)
def export_requirements(
    project_id: UUID, data: ExportIn, actor: CurrentActor, session: DbSession
) -> Response:
    """One or more requirements of the project as a file (Word, Excel, PDF, Markdown or JSON)."""
    content, filename, media_type = service.export(session, actor, project_id, data)
    return Response(
        content,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )
