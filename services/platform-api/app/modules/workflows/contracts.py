"""Public interface of the workflows module."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.modules.requirements import contracts as requirements
from app.modules.workflows import service
from app.shared.actor import Actor


class PendingReview(BaseModel):
    id: UUID
    requirement_id: UUID
    project_id: UUID
    role: str
    version_label: str
    kind: str = "signoff"


def pending_reviews_for_user(session: Session, user_id: UUID) -> list[PendingReview]:
    return [
        PendingReview.model_validate(r, from_attributes=True)
        for r in service.pending_reviews_for_user(session, user_id)
    ]


class ReviewRecord(BaseModel):
    """One review or sign-off request on a version, and what the reviewer decided."""

    kind: str
    role: str
    reviewer_id: UUID
    version_label: str
    decision: str
    comment: str | None
    mfa_verified: bool
    decided_at: datetime | None
    created_at: datetime


def review_records(session: Session, requirement_id: UUID) -> list[ReviewRecord]:
    """Oldest first; cancelled requests are left out."""
    return [
        ReviewRecord.model_validate(r, from_attributes=True)
        for r in reversed(service.reviews_for(session, requirement_id))
        if r.decision != "cancelled"
    ]


def analysis_completed(session: Session, actor: Actor, requirement_id: UUID, run_id: UUID) -> None:
    """Deterministic step: once the requirement analyst has run successfully on a requirement
    still at intake, the workflow moves it to the AI analysis stage (recorded as a transition).

    Only this one forward move is automatic; it approves nothing, and every later stage still
    needs a person. Requirements past intake, or locked, are left where they are."""
    req = requirements.load_requirement(session, requirement_id)
    if req.stage != "intake" or req.is_locked:
        return
    service._log(
        session,
        actor,
        req,
        "ai_analysis",
        req.status,
        f"Requirement analyst run {run_id} completed",
    )
