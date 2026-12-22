from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, UploadFile, status
from fastapi.responses import Response
from sqlalchemy import func, select

from app.core.config import Settings, get_settings
from app.core.errors import ValidationFailedError
from app.modules.audit.contracts import record_event
from app.modules.documents import service
from app.modules.documents.models import Document, DocumentBlob, Statement
from app.modules.documents.schemas import AcceptIn, DocumentOut, RejectIn, StatementOut
from app.modules.identity.contracts import CurrentActor
from app.modules.projects import contracts as projects
from app.modules.requirements import contracts as requirements
from app.shared.db.session import DbSession

router = APIRouter(tags=["documents"])


def _out(session: DbSession, docs: list[Document]) -> list[DocumentOut]:
    counts: dict[tuple[object, str], int] = {}
    if docs:
        for doc_id, st, n in session.execute(
            select(Statement.document_id, Statement.status, func.count())
            .where(Statement.document_id.in_([d.id for d in docs]))
            .group_by(Statement.document_id, Statement.status)
        ).all():
            counts[(doc_id, st)] = int(n)
    out = []
    for d in docs:
        o = DocumentOut.model_validate(d)
        o.pending, o.accepted = counts.get((d.id, "pending"), 0), counts.get((d.id, "accepted"), 0)
        o.rejected = counts.get((d.id, "rejected"), 0)
        out.append(o)
    return out


@router.post("/requirements/{requirement_id}/documents", status_code=status.HTTP_201_CREATED)
async def upload(
    requirement_id: UUID,
    file: UploadFile,
    actor: CurrentActor,
    session: DbSession,
    settings: Annotated[Settings, Depends(get_settings)],
) -> DocumentOut:
    data = await file.read(settings.upload_max_bytes + 1)
    if len(data) > settings.upload_max_bytes:
        raise ValidationFailedError(
            f"Files are limited to {settings.upload_max_bytes // (1024 * 1024)} MB"
        )
    doc = service.upload(
        session, settings, actor, requirement_id, file.filename or "document", data
    )
    return _out(session, [doc])[0]


@router.get("/requirements/{requirement_id}/documents")
def list_documents(
    requirement_id: UUID, actor: CurrentActor, session: DbSession
) -> list[DocumentOut]:
    requirements.get_requirement(session, actor, requirement_id)
    docs = list(
        session.scalars(
            select(Document)
            .where(Document.requirement_id == requirement_id)
            .order_by(Document.created_at.desc())
        )
    )
    return _out(session, docs)


@router.post("/projects/{project_id}/documents", status_code=status.HTTP_201_CREATED)
async def upload_project_document(
    project_id: UUID,
    file: UploadFile,
    actor: CurrentActor,
    session: DbSession,
    settings: Annotated[Settings, Depends(get_settings)],
) -> DocumentOut:
    """Add current-system documentation to the project (not to one requirement)."""
    data = await file.read(settings.upload_max_bytes + 1)
    if len(data) > settings.upload_max_bytes:
        raise ValidationFailedError(
            f"Files are limited to {settings.upload_max_bytes // (1024 * 1024)} MB"
        )
    doc = service.upload_to_project(
        session, settings, actor, project_id, file.filename or "document", data
    )
    return _out(session, [doc])[0]


@router.get("/projects/{project_id}/documents")
def list_project_documents(
    project_id: UUID, actor: CurrentActor, session: DbSession
) -> list[DocumentOut]:
    """The project's current-system documentation, newest first."""
    projects.get_visible_project(session, actor, project_id)
    docs = list(
        session.scalars(
            select(Document)
            .where(Document.project_id == project_id, Document.requirement_id.is_(None))
            .order_by(Document.created_at.desc())
        )
    )
    return _out(session, docs)


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(document_id: UUID, actor: CurrentActor, session: DbSession) -> Response:
    service.delete_project_document(session, actor, document_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/documents/{document_id}/retry")
def retry(
    document_id: UUID,
    actor: CurrentActor,
    session: DbSession,
    settings: Annotated[Settings, Depends(get_settings)],
) -> DocumentOut:
    return _out(session, [service.retry(session, settings, actor, document_id)])[0]


@router.get("/documents/{document_id}/download")
def download(document_id: UUID, actor: CurrentActor, session: DbSession) -> Response:
    doc = service._visible_doc(session, actor, document_id)
    blob = session.get(DocumentBlob, doc.id)
    record_event(
        session,
        actor,
        action="document.downloaded",
        entity_type="document",
        entity_id=doc.id,
        project_id=doc.project_id,
        summary=f"Downloaded {doc.filename}",
    )
    return Response(
        content=blob.data if blob else b"",
        media_type=doc.content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{doc.filename}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@router.get("/documents/{document_id}/statements")
def list_statements(
    document_id: UUID, actor: CurrentActor, session: DbSession
) -> list[StatementOut]:
    doc = service._visible_doc(session, actor, document_id)
    rows = session.scalars(
        select(Statement).where(Statement.document_id == doc.id).order_by(Statement.seq)
    )
    return [StatementOut.model_validate(s) for s in rows]


@router.post("/documents/{document_id}/statements/accept")
def accept(
    document_id: UUID, data: AcceptIn, actor: CurrentActor, session: DbSession
) -> dict[str, int]:
    return {
        "accepted": service.accept(
            session, actor, document_id, data.statement_ids, dict(data.type_overrides)
        )
    }


@router.post("/documents/{document_id}/statements/reject")
def reject(
    document_id: UUID, data: RejectIn, actor: CurrentActor, session: DbSession
) -> dict[str, int]:
    return {
        "rejected": service.reject(session, actor, document_id, data.statement_ids, data.reason)
    }
