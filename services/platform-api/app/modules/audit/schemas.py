from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class AuditEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    sequence: int
    occurred_at: datetime
    actor_id: UUID
    actor_name: str
    auth_method: str
    action: str
    entity_type: str
    entity_id: UUID | None
    project_id: UUID | None
    request_id: str | None
    summary: str
    changes: dict[str, Any] | None
    metadata: dict[str, Any] | None = Field(default=None, validation_alias="event_metadata")


class ChainVerification(BaseModel):
    valid: bool
    events_checked: int
    first_broken_sequence: int | None = None
