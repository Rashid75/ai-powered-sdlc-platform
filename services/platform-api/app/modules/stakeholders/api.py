from datetime import date, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.modules.identity import contracts as identity
from app.modules.identity.contracts import CurrentActor, Permission
from app.modules.policies import contracts as policies
from app.modules.requirements import contracts as requirements
from app.modules.stakeholders import service
from app.modules.stakeholders.models import Comment, Question
from app.modules.stakeholders.schemas import (
    AnswerAssistIn,
    AnswerAssistOut,
    AnswerIn,
    AnswerOut,
    AssignmentIn,
    AssignmentOut,
    CloseIn,
    CommentEdit,
    CommentIn,
    CommentOut,
    ConfirmQuestionIn,
    ConflictIn,
    ConflictOut,
    DecisionIn,
    DecisionOut,
    DismissIn,
    FinalDraftEdit,
    FollowUpIn,
    QuestionCreate,
    QuestionOut,
    QuestionUpdate,
    RemindIn,
    ReopenIn,
    ReopenOut,
    SendIn,
    SendPlanIn,
    SendPlanOut,
    StakeholderOverview,
    SuggestionOut,
)
from app.shared.db.session import DbSession

router = APIRouter(tags=["stakeholders"])
R = "/requirements/{requirement_id}"


def _names(session: Session, ids: list[UUID | None]) -> dict[UUID, str]:
    users = identity.get_users(session, [i for i in ids if i])
    return {k: v.display_name for k, v in users.items()}


def _questions_out(session: Session, qs: list[Question]) -> list[QuestionOut]:
    answers = service.answers_for(session, [q.id for q in qs])
    reopens = service.reopens_for(session, [q.id for q in qs])
    owners = {
        rid: requirements.load_requirement(session, rid).owner_id
        for rid in {q.requirement_id for q in qs}
    }
    confirmers = {q.id: service.confirmer_of(q, owners[q.requirement_id]) for q in qs}
    names = _names(
        session,
        [q.owner_id for q in qs]
        + [a.author_id for lst in answers.values() for a in lst]
        + [r.created_by for lst in reopens.values() for r in lst]
        + list(confirmers.values()),
    )
    today = date.today()
    out = []
    for q in qs:
        o = QuestionOut.model_validate(q)
        o.owner_name = names.get(q.owner_id) if q.owner_id else None
        o.is_overdue = bool(q.status == "open" and q.due_date and q.due_date < today)
        o.answers = []
        for a in answers.get(q.id, []):
            ao = AnswerOut.model_validate(a)
            ao.author_name = names.get(a.author_id)
            o.answers.append(ao)
        o.confirmer_id = confirmers[q.id]
        o.confirmer_name = names.get(confirmers[q.id])
        o.raised_in_review = q.confirmer_id is not None
        o.reopens = []
        for r in reopens.get(q.id, []):
            ro = ReopenOut.model_validate(r)
            ro.by_name = names.get(r.created_by)
            o.reopens.append(ro)
        out.append(o)
    return out


def _comments_out(session: Session, cs: list[Comment]) -> list[CommentOut]:
    names = _names(session, [c.author_id for c in cs])
    out = []
    for c in cs:
        o = CommentOut.model_validate(c)
        o.author_name = names.get(c.author_id)
        out.append(o)
    return out


# ---------------------------------------------------------------- assignments


@router.get(f"{R}/stakeholders")
def overview(requirement_id: UUID, actor: CurrentActor, session: DbSession) -> StakeholderOverview:
    req = requirements.get_requirement(session, actor, requirement_id)
    template = policies.get_template(session, req.template_id)
    # Stakeholders added before the phase roles were narrowed (operations, UX, ...) are not part
    # of this phase: they are not shown and are dropped when questions are sent.
    rows = [
        a for a in service.assignments(session, requirement_id) if a.role in service.PHASE_ROLES
    ]
    names = _names(session, [a.user_id for a in rows])
    qs = service.questions(session, requirement_id)
    today = date.today()
    active = [q for q in qs if q.status in ("draft", "open", "answered")]
    live = [a for a in rows if a.status != "removed"]
    by_role: dict[str, UUID] = {}
    for a in live:
        by_role.setdefault(a.role, a.user_id)
    fallback = by_role.get("business_analyst", req.owner_id)
    planned = [(q, service.planned_owner(q, by_role, fallback)) for q in active]
    out = []
    for a in rows:
        o = AssignmentOut.model_validate(a)
        o.user_name = names.get(a.user_id)
        o.responsibility = service.responsibility(a.role, template.approval_roles)
        # A person holding several roles is counted once, on their first role.
        mine = (
            [q for q, owner in planned if owner == a.user_id]
            if by_role.get(a.role) == a.user_id
            else []
        )
        o.question_count = len(mine)
        dues = [q.due_date or today + timedelta(days=5) for q in mine]
        o.respond_by = min(dues) if dues else None
        out.append(o)
    return StakeholderOverview(
        assignments=out,
        template_name=template.name,
        mandatory_roles=template.mandatory_stakeholder_roles,
        approval_roles=template.approval_roles,
        phase_roles=list(service.PHASE_ROLES),
        draft_questions=sum(1 for q in qs if q.status == "draft"),
        open_questions=len(active),
        mandatory_open=sum(1 for q in active if q.is_mandatory),
        overdue=sum(1 for q in qs if q.status == "open" and q.due_date and q.due_date < today),
        open_conflicts=sum(
            1
            for c in service.conflicts(session, requirement_id)
            if c.status == "open" and c.kind == "conflict"
        ),
    )


@router.post(f"{R}/stakeholders/send-questions")
def send_plan(
    requirement_id: UUID, data: SendPlanIn, actor: CurrentActor, session: DbSession
) -> SendPlanOut:
    sent, recipients, unassigned = service.send_plan(
        session, actor, requirement_id, data.include_ids
    )
    return SendPlanOut(sent=len(sent), recipients=recipients, unassigned=unassigned)


@router.get(f"{R}/stakeholders/suggestions")
def suggestions(
    requirement_id: UUID, actor: CurrentActor, session: DbSession
) -> list[SuggestionOut]:
    return [SuggestionOut(**s) for s in service.suggest(session, actor, requirement_id)]


@router.post(f"{R}/stakeholders/suggestions/apply")
def apply_suggestions(
    requirement_id: UUID, actor: CurrentActor, session: DbSession
) -> list[AssignmentOut]:
    return [
        AssignmentOut.model_validate(a)
        for a in service.apply_suggestions(session, actor, requirement_id)
    ]


@router.post(f"{R}/stakeholders", status_code=status.HTTP_201_CREATED)
def assign(
    requirement_id: UUID, data: AssignmentIn, actor: CurrentActor, session: DbSession
) -> AssignmentOut:
    return AssignmentOut.model_validate(service.assign(session, actor, requirement_id, data))


@router.delete(f"{R}/stakeholders/{{assignment_id}}", status_code=status.HTTP_204_NO_CONTENT)
def remove(
    requirement_id: UUID, assignment_id: UUID, actor: CurrentActor, session: DbSession
) -> None:
    service.remove_assignment(session, actor, requirement_id, assignment_id)


# ---------------------------------------------------------------- questions


@router.get(f"{R}/questions")
def list_questions(
    requirement_id: UUID, actor: CurrentActor, session: DbSession
) -> list[QuestionOut]:
    requirements.get_requirement(session, actor, requirement_id)
    return _questions_out(session, service.questions(session, requirement_id))


@router.post(f"{R}/questions", status_code=status.HTTP_201_CREATED)
def create_question(
    requirement_id: UUID, data: QuestionCreate, actor: CurrentActor, session: DbSession
) -> QuestionOut:
    return _questions_out(session, [service.create_question(session, actor, requirement_id, data)])[
        0
    ]


@router.post(f"{R}/questions/from-template", status_code=status.HTTP_201_CREATED)
def import_bank(requirement_id: UUID, actor: CurrentActor, session: DbSession) -> list[QuestionOut]:
    return _questions_out(session, service.import_question_bank(session, actor, requirement_id))


@router.post(f"{R}/findings/{{finding_id}}/ask", status_code=status.HTTP_201_CREATED)
def ask_about_finding(
    requirement_id: UUID, finding_id: UUID, actor: CurrentActor, session: DbSession
) -> QuestionOut:
    q = service.ask_about_finding(session, actor, requirement_id, finding_id)
    return _questions_out(session, [q])[0]


@router.post(f"{R}/questions/remind")
def remind(
    requirement_id: UUID, data: RemindIn, actor: CurrentActor, session: DbSession
) -> dict[str, int]:
    count = service.remind(
        session, actor, requirement_id, data.question_ids, escalate=data.escalate
    )
    return {"notified": count}


@router.post(f"{R}/questions/send")
def send(
    requirement_id: UUID, data: SendIn, actor: CurrentActor, session: DbSession
) -> list[QuestionOut]:
    return _questions_out(
        session, service.send_questions(session, actor, requirement_id, data.question_ids)
    )


@router.patch(f"{R}/questions/{{question_id}}")
def update_question(
    requirement_id: UUID,
    question_id: UUID,
    data: QuestionUpdate,
    actor: CurrentActor,
    session: DbSession,
) -> QuestionOut:
    return _questions_out(
        session, [service.update_question(session, actor, requirement_id, question_id, data)]
    )[0]


@router.post(f"{R}/questions/{{question_id}}/answers", status_code=status.HTTP_201_CREATED)
def answer(
    requirement_id: UUID, question_id: UUID, data: AnswerIn, actor: CurrentActor, session: DbSession
) -> AnswerOut:
    return AnswerOut.model_validate(
        service.answer(session, actor, requirement_id, question_id, data)
    )


@router.post(f"{R}/questions/{{question_id}}/answers/final")
def answer_as_final(
    requirement_id: UUID, question_id: UUID, data: AnswerIn, actor: CurrentActor, session: DbSession
) -> QuestionOut:
    """The requirement owner answers their own question: saved and confirmed in one step."""
    q = service.answer_as_final(session, actor, requirement_id, question_id, data)
    return _questions_out(session, [q])[0]


@router.post(f"{R}/questions/{{question_id}}/answers/assist")
def assist_answer(
    requirement_id: UUID,
    question_id: UUID,
    data: AnswerAssistIn,
    actor: CurrentActor,
    session: DbSession,
    settings: Annotated[Settings, Depends(get_settings)],
) -> AnswerAssistOut:
    """Assignee only: an AI draft of their answer, for them to edit and submit (not saved)."""
    return service.assist_answer(session, settings, actor, requirement_id, question_id, data)


@router.post(f"{R}/questions/{{question_id}}/send-for-review")
def send_for_review(
    requirement_id: UUID, question_id: UUID, actor: CurrentActor, session: DbSession
) -> QuestionOut:
    q = service.send_for_review(session, actor, requirement_id, question_id)
    return _questions_out(session, [q])[0]


@router.post(f"{R}/questions/{{question_id}}/final-answer/draft")
def draft_final_answer(
    requirement_id: UUID,
    question_id: UUID,
    actor: CurrentActor,
    session: DbSession,
    settings: Annotated[Settings, Depends(get_settings)],
) -> QuestionOut:
    """AI draft of the final answer from the answers, replies and discussion, kept on the
    question for reviewers to edit and the requirement owner to confirm."""
    q = service.draft_final_answer(session, settings, actor, requirement_id, question_id)
    return _questions_out(session, [q])[0]


@router.patch(f"{R}/questions/{{question_id}}/final-answer/draft")
def edit_final_draft(
    requirement_id: UUID,
    question_id: UUID,
    data: FinalDraftEdit,
    actor: CurrentActor,
    session: DbSession,
) -> QuestionOut:
    q = service.edit_final_draft(session, actor, requirement_id, question_id, data.final_answer)
    return _questions_out(session, [q])[0]


@router.post(f"{R}/questions/{{question_id}}/confirm-question")
def confirm_question(
    requirement_id: UUID,
    question_id: UUID,
    data: ConfirmQuestionIn,
    actor: CurrentActor,
    session: DbSession,
) -> QuestionOut:
    q = service.confirm_question(session, actor, requirement_id, question_id, data.final_answer)
    return _questions_out(session, [q])[0]


@router.post(f"{R}/questions/{{question_id}}/reopen")
def reopen(
    requirement_id: UUID, question_id: UUID, data: ReopenIn, actor: CurrentActor, session: DbSession
) -> QuestionOut:
    q = service.reopen(session, actor, requirement_id, question_id, data.reason)
    return _questions_out(session, [q])[0]


@router.post(f"{R}/questions/{{question_id}}/close")
def close(
    requirement_id: UUID, question_id: UUID, data: CloseIn, actor: CurrentActor, session: DbSession
) -> QuestionOut:
    return _questions_out(
        session, [service.close(session, actor, requirement_id, question_id, data.reason)]
    )[0]


@router.post("/admin/questions/run-reminders")
def run_reminders(
    actor: CurrentActor, session: DbSession, settings: Annotated[Settings, Depends(get_settings)]
) -> dict[str, int]:
    """Send reminders and escalations for overdue questions (normally on a schedule)."""
    identity.require(session, actor, Permission.PLATFORM_ADMIN)
    return service.run_reminders(session, settings)


# ---------------------------------------------------------------- conflicts and decisions


@router.get(f"{R}/conflicts")
def list_conflicts(
    requirement_id: UUID, actor: CurrentActor, session: DbSession
) -> list[ConflictOut]:
    requirements.get_requirement(session, actor, requirement_id)
    return [ConflictOut.model_validate(c) for c in service.conflicts(session, requirement_id)]


@router.post(f"{R}/conflicts", status_code=status.HTTP_201_CREATED)
def create_conflict(
    requirement_id: UUID, data: ConflictIn, actor: CurrentActor, session: DbSession
) -> ConflictOut:
    return ConflictOut.model_validate(service.create_conflict(session, actor, requirement_id, data))


@router.post(f"{R}/conflicts/{{conflict_id}}/dismiss")
def dismiss_conflict(
    requirement_id: UUID,
    conflict_id: UUID,
    data: DismissIn,
    actor: CurrentActor,
    session: DbSession,
) -> ConflictOut:
    return ConflictOut.model_validate(
        service.dismiss_conflict(session, actor, requirement_id, conflict_id, data.reason)
    )


@router.post(f"{R}/conflicts/{{conflict_id}}/follow-up")
def ask_follow_up(
    requirement_id: UUID,
    conflict_id: UUID,
    data: FollowUpIn,
    actor: CurrentActor,
    session: DbSession,
) -> ConflictOut:
    return ConflictOut.model_validate(
        service.ask_follow_up(session, actor, requirement_id, conflict_id, data)
    )


@router.get(f"{R}/decisions")
def list_decisions(
    requirement_id: UUID, actor: CurrentActor, session: DbSession
) -> list[DecisionOut]:
    requirements.get_requirement(session, actor, requirement_id)
    rows = service.decisions(session, requirement_id)
    names = _names(session, [d.decided_by for d in rows])
    out = []
    for d in rows:
        o = DecisionOut.model_validate(d)
        o.decided_by_name = names.get(d.decided_by)
        out.append(o)
    return out


@router.post(f"{R}/decisions", status_code=status.HTTP_201_CREATED)
def record_decision(
    requirement_id: UUID, data: DecisionIn, actor: CurrentActor, session: DbSession
) -> DecisionOut:
    return DecisionOut.model_validate(service.record_decision(session, actor, requirement_id, data))


# ---------------------------------------------------------------- comments


@router.get(f"{R}/comments")
def list_comments(
    requirement_id: UUID,
    actor: CurrentActor,
    session: DbSession,
    entity_type: str | None = None,
    entity_id: UUID | None = None,
) -> list[CommentOut]:
    requirements.get_requirement(session, actor, requirement_id)
    return _comments_out(session, service.comments(session, requirement_id, entity_type, entity_id))


@router.post(f"{R}/comments", status_code=status.HTTP_201_CREATED)
def add_comment(
    requirement_id: UUID, data: CommentIn, actor: CurrentActor, session: DbSession
) -> CommentOut:
    return _comments_out(session, [service.add_comment(session, actor, requirement_id, data)])[0]


@router.patch(f"{R}/comments/{{comment_id}}")
def edit_comment(
    requirement_id: UUID,
    comment_id: UUID,
    data: CommentEdit,
    actor: CurrentActor,
    session: DbSession,
) -> CommentOut:
    return _comments_out(
        session, [service.edit_comment(session, actor, requirement_id, comment_id, data.body)]
    )[0]


@router.delete(f"{R}/comments/{{comment_id}}", status_code=status.HTTP_204_NO_CONTENT)
def delete_comment(
    requirement_id: UUID, comment_id: UUID, actor: CurrentActor, session: DbSession
) -> None:
    service.edit_comment(session, actor, requirement_id, comment_id, None, delete=True)
