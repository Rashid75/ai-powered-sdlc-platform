"""Public interface of the documents module."""

from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.documents.models import Document, Statement

__all__ = ["accepted_statements", "extracted_document_count"]


def extracted_document_count(session: Session, requirement_id: UUID) -> int:
    """Source documents of a requirement whose text was extracted (used as analysis sources)."""
    return int(
        session.scalar(
            select(func.count())
            .select_from(Document)
            .where(Document.requirement_id == requirement_id, Document.status == "extracted")
        )
        or 0
    )


def accepted_statements(
    session: Session, project_id: UUID, *, limit: int = 2000
) -> list[dict[str, Any]]:
    """Statements a person accepted from the project's uploaded documents (pending and rejected ones
    are never used). Read-only; used to check new requirements against existing documentation."""
    rows = session.execute(
        select(Statement, Document.filename)
        .join(Document, Document.id == Statement.document_id)
        .where(Document.project_id == project_id, Statement.status == "accepted")
        .order_by(Document.filename, Statement.seq)
        .limit(limit)
    ).all()
    return [
        {
            "requirement_id": st.requirement_id,
            "document_id": st.document_id,
            "filename": filename,
            "seq": st.seq,
            "page": st.page,
            "section": st.section,
            "text": st.text,
        }
        for st, filename in rows
    ]
