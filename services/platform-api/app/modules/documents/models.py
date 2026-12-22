from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.db.base import AuditedEntity, Base

SCHEMA = "documents"


class Document(AuditedEntity, Base):
    """A source document of one requirement, or (requirement_id NULL) project-level documentation
    of the current system."""

    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("requirement_id", "sha256"),
        CheckConstraint("status IN ('uploaded', 'extracted', 'failed')", name="status"),
        Index(
            "uq_documents_project_sha256",
            "project_id",
            "sha256",
            unique=True,
            postgresql_where=text("requirement_id IS NULL"),
        ),
        {"schema": SCHEMA},
    )

    project_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False, index=True)
    requirement_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True), index=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="uploaded")
    page_count: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(Text)


class DocumentBlob(Base):
    """File bytes, kept apart so listings never load them. Move to encrypted object storage
    (e.g. in-region S3 with SSE-KMS) for production volumes."""

    __tablename__ = "blobs"
    __table_args__ = ({"schema": SCHEMA},)

    document_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{SCHEMA}.documents.id", ondelete="CASCADE"), primary_key=True
    )
    data: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)


class Statement(AuditedEntity, Base):
    __tablename__ = "statements"
    __table_args__ = (
        UniqueConstraint("document_id", "seq"),
        CheckConstraint("status IN ('pending', 'accepted', 'rejected')", name="status"),
        {"schema": SCHEMA},
    )

    document_id: Mapped[UUID] = mapped_column(
        ForeignKey(f"{SCHEMA}.documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    requirement_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True), index=True)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    page: Mapped[int | None] = mapped_column(Integer)
    section: Mapped[str | None] = mapped_column(String(200))
    suggested_type: Mapped[str] = mapped_column(String(30), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="pending")
    item_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    rejected_reason: Mapped[str | None] = mapped_column(Text)
