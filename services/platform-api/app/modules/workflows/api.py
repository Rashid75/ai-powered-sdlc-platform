from uuid import UUID

from fastapi import APIRouter, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.identity import contracts as identity
from app.modules.identity.contracts import CurrentActor
from app.modules.policies import contracts as policies
from app.modules.requirements import contracts as requirements
from app.modules.requirements.contracts import RequirementSummary
from app.modules.workflows import service
from app.modules.workflows.models import ChangeRequest, Handoff, Review, Transition
from app.modules.workflows.schemas import (
    ChangeRequestOut,
    ChangeResolveIn,
    CheckOut,
    DecisionIn,
    GateOut,
    HandoffIn,
    HandoffOut,
    MissingIn,
    MoveIn,
    ReviewOut,
    SubmitIn,
    TransitionOut,
)
from app.shared.db.session import DbSession

router = APIRouter(prefix="/requirements/{requirement_id}", tags=["workflow"])


def _reviews_out(session: Session, rows: list[Review]) -> list[ReviewOut]:
    names = identity.get_users(session, [r.reviewer_id for r in rows])
    out = []
    for r in rows:
        o = ReviewOut.model_validate(r)
        o.reviewer_name = names[r.reviewer_id].display_name if r.reviewer_id in names else None
        out.append(o)
    return out


def _gate(session: Session, req: RequirementSummary) -> GateOut:
    template = policies.get_template(session, req.template_id)
    checks = service.evaluate_gate(session, req)
    signed = sorted(
        {
            r.role
            for r in service.reviews_for(session, req.id)
            if r.kind == "signoff"
            and r.decision == "approved"
            and r.version_label == req.current_version_label
        }
    )
    return GateOut(
        ready=all(c.passed for c in checks),
        checks=[CheckOut(**c.__dict__) for c in checks],
        approval_roles=template.approval_roles,
        signed_roles=signed,
    )


@router.get("/gate")
def gate(requirement_id: UUID, actor: CurrentActor, session: DbSession) -> GateOut:
    return _gate(session, requirements.get_requirement(session, actor, requirement_id))


@router.post("/transitions")
def move(
    requirement_id: UUID, data: MoveIn, actor: CurrentActor, session: DbSession
) -> dict[str, str]:
    req = service.move(session, actor, requirement_id, data.to_stage, data.reason)
    return {"stage": req.stage, "status": req.status}


@router.get("/transitions")
def history(requirement_id: UUID, actor: CurrentActor, session: DbSession) -> list[TransitionOut]:
    requirements.get_requirement(session, actor, requirement_id)
    rows = session.scalars(
        select(Transition)
        .where(Transition.requirement_id == requirement_id)
        .order_by(Transition.created_at)
    )
    return [TransitionOut.model_validate(t) for t in rows]


@router.post("/send-for-review", status_code=status.HTTP_201_CREATED)
def send_for_review(
    requirement_id: UUID, data: SubmitIn, actor: CurrentActor, session: DbSession
) -> list[ReviewOut]:
    return _reviews_out(session, service.send_for_review(session, actor, requirement_id, data.note))


@router.post("/reviews/{review_id}/missing")
def report_missing(
    requirement_id: UUID, review_id: UUID, data: MissingIn, actor: CurrentActor, session: DbSession
) -> ReviewOut:
    review = service.report_missing(
        session,
        actor,
        requirement_id,
        review_id,
        issue_type=data.issue_type,
        what=data.what,
        question=data.question,
        owner_id=data.owner_id,
        due=data.due_date,
    )
    return _reviews_out(session, [review])[0]


@router.post("/submit", status_code=status.HTTP_201_CREATED)
def submit(
    requirement_id: UUID, data: SubmitIn, actor: CurrentActor, session: DbSession
) -> list[ReviewOut]:
    return _reviews_out(session, service.submit(session, actor, requirement_id, data.note))


@router.get("/reviews")
def reviews(requirement_id: UUID, actor: CurrentActor, session: DbSession) -> list[ReviewOut]:
    requirements.get_requirement(session, actor, requirement_id)
    return _reviews_out(session, service.reviews_for(session, requirement_id))


@router.post("/reviews/{review_id}/decision")
def decide(
    requirement_id: UUID, review_id: UUID, data: DecisionIn, actor: CurrentActor, session: DbSession
) -> ReviewOut:
    return _reviews_out(
        session,
        [
            service.decide(
                session,
                actor,
                requirement_id,
                review_id,
                data.decision,
                data.comment,
                data.checklist,
            )
        ],
    )[0]


@router.post("/handoff", status_code=status.HTTP_201_CREATED)
def handoff(
    requirement_id: UUID, data: HandoffIn, actor: CurrentActor, session: DbSession
) -> HandoffOut:
    return HandoffOut.model_validate(service.handoff(session, actor, requirement_id, data.notes))


@router.get("/handoffs")
def handoffs(requirement_id: UUID, actor: CurrentActor, session: DbSession) -> list[HandoffOut]:
    requirements.get_requirement(session, actor, requirement_id)
    rows = session.scalars(select(Handoff).where(Handoff.requirement_id == requirement_id))
    return [HandoffOut.model_validate(h) for h in rows]


def _changes_out(session: Session, rows: list[ChangeRequest]) -> list[ChangeRequestOut]:
    names = identity.get_users(
        session, [r.created_by for r in rows] + [r.resolved_by for r in rows if r.resolved_by]
    )
    out = []
    for r in rows:
        o = ChangeRequestOut.model_validate(r)
        o.requested_by_name = names[r.created_by].display_name if r.created_by in names else None
        if r.resolved_by and r.resolved_by in names:
            o.resolved_by_name = names[r.resolved_by].display_name
        out.append(o)
    return out


@router.get("/change-requests")
def change_requests(
    requirement_id: UUID, actor: CurrentActor, session: DbSession
) -> list[ChangeRequestOut]:
    requirements.get_requirement(session, actor, requirement_id)
    return _changes_out(session, service.change_requests(session, requirement_id))


@router.post("/change-requests/{change_id}")
def resolve_change(
    requirement_id: UUID,
    change_id: UUID,
    data: ChangeResolveIn,
    actor: CurrentActor,
    session: DbSession,
) -> ChangeRequestOut:
    change = service.resolve_change(
        session, actor, requirement_id, change_id, done=data.done, resolution=data.resolution
    )
    return _changes_out(session, [change])[0]
