from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, String, Text
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.db.base import AuditedEntity, Base

SCHEMA = "projects"


class Project(AuditedEntity, Base):
    __tablename__ = "projects"
    __table_args__ = (
        CheckConstraint("status IN ('active','archived','deleted')", name="status"),
        CheckConstraint(
            "data_classification IN ('internal','confidential','restricted')",
            name="data_classification",
        ),
        CheckConstraint("key ~ '^[A-Z][A-Z0-9]{1,9}$'", name="key_format"),
        {"schema": SCHEMA},
    )

    key: Mapped[str] = mapped_column(String(10), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="active")
    # Drives which AI models may process this project's content (see ai_providers).
    data_classification: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="confidential"
    )
    owner_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Soft delete: hidden and closed to everyone, records kept; an administrator can restore it.
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_by: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    delete_reason: Mapped[str | None] = mapped_column(Text)
