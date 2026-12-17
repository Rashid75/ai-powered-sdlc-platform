"""Public interface of the documents module."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.documents.models import Document

__all__ = ["extracted_document_count"]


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
