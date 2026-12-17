from typing import Any

from sqlalchemy import Boolean, CheckConstraint, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.db.base import AuditedEntity, Base

SCHEMA = "policies"


class Template(AuditedEntity, Base):
    """A versioned policy for one requirement type. Editing creates a new version; requirements
    keep the exact version they were created with."""

    __tablename__ = "templates"
    __table_args__ = (
        UniqueConstraint("code", "version"),
        CheckConstraint("min_quality_score BETWEEN 0 AND 100", name="min_quality_score"),
        {"schema": SCHEMA},
    )

    code: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    requirement_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    mandatory_sections: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, server_default="[]"
    )
    mandatory_stakeholder_roles: Mapped[list[str]] = mapped_column(
        ARRAY(String(40)), nullable=False, server_default="{}"
    )
    approval_roles: Mapped[list[str]] = mapped_column(
        ARRAY(String(40)), nullable=False, server_default="{}"
    )
    question_bank: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, server_default="[]"
    )
    min_quality_score: Mapped[int] = mapped_column(Integer, nullable=False, server_default="80")
    ai_authority: Mapped[dict[str, bool]] = mapped_column(
        JSONB, nullable=False, server_default="{}"
    )
