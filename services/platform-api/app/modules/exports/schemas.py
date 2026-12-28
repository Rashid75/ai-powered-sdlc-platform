from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

ExportFormat = Literal["docx", "xlsx", "pdf", "markdown", "json"]
SectionKey = Literal["answers", "decisions", "approvals", "quality", "changes"]
ALL_SECTIONS: tuple[SectionKey, ...] = (
    "answers",
    "decisions",
    "approvals",
    "quality",
    "changes",
)
MAX_REQUIREMENTS = 200


class ExportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    format: ExportFormat
    requirement_ids: list[UUID] = Field(min_length=1, max_length=MAX_REQUIREMENTS)
    # "current" (the working copy, or the baseline once approved), "baseline" (the latest approved
    # version), or a version label such as "1.0" when exporting a single requirement.
    version: Annotated[str, StringConstraints(pattern=r"^(current|baseline|\d+\.\d+)$")] = "current"
    sections: list[SectionKey] = Field(default_factory=lambda: list(ALL_SECTIONS))
    include_ai_suggestions: bool = False
