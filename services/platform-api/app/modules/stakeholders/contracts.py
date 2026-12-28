"""Public interface of the stakeholders module."""

from collections.abc import Sequence
from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.audit.contracts import record_event
from app.modules.policies import contracts as policies
from app.modules.requirements import contracts as requirements
from app.modules.stakeholders import service
from app.modules.stakeholders.models import Assignment, Conflict, Question
from app.shared.actor import Actor


class QuestionSummary(BaseModel):
    id: UUID
    requirement_id: UUID
    project_id: UUID
    key: str
    text: str
    status: str
    is_mandatory: bool
    section: str | None = None
    origin: str | None = None
    owner_id: UUID | None
    due_date: date | None
    accepted_answer: str | None = None
    answers: list[str] = []
    answered_at: datetime | None = None


class GateCounts(BaseModel):
    mandatory_unanswered: int
    # Conflicts a person raised block approval; the Answer Checker's warnings do not.
    open_conflicts: int
    open_ai_warnings: int
    assigned_roles: list[str]


def question_link(requirement_id: UUID, question_id: UUID) -> str:
    return service.question_link(requirement_id, question_id)


def gate_counts(session: Session, requirement_id: UUID) -> GateCounts:
    mandatory = (
        session.scalar(
            select(func.count())
            .select_from(Question)
            .where(
                Question.requirement_id == requirement_id,
                Question.is_mandatory.is_(True),
                Question.status.in_(("draft", "open", "answered")),
            )
        )
        or 0
    )
    open_ = [c for c in service.conflicts(session, requirement_id) if c.status == "open"]
    ai_warnings = sum(1 for c in open_ if c.origin == "ai")
    roles = sorted(
        {a.role for a in service.assignments(session, requirement_id) if a.status == "assigned"}
    )
    return GateCounts(
        mandatory_unanswered=int(mandatory),
        open_conflicts=len(open_) - ai_warnings,
        open_ai_warnings=ai_warnings,
        assigned_roles=roles,
    )


def unconfirmed_questions(session: Session, requirement_id: UUID) -> int:
    """Questions not yet confirmed by the BA (or closed). Elicitation is complete only at zero."""
    return int(
        session.scalar(
            select(func.count())
            .select_from(Question)
            .where(
                Question.requirement_id == requirement_id,
                Question.status.in_(("draft", "open", "answered")),
            )
        )
        or 0
    )


def assigned_user_ids(
    session: Session, requirement_id: UUID, roles: Sequence[str] | None = None
) -> list[UUID]:
    return sorted(
        {
            a.user_id
            for a in service.assignments(session, requirement_id)
            if a.status == "assigned" and (roles is None or a.role in roles)
        }
    )


def questions_with_answers(session: Session, requirement_id: UUID) -> list[QuestionSummary]:
    qs = service.questions(session, requirement_id)
    answers = service.answers_for(session, [q.id for q in qs])
    out = []
    for q in qs:
        accepted = next((a.body for a in answers.get(q.id, []) if a.is_accepted), None)
        latest = answers.get(q.id, [])
        out.append(
            QuestionSummary.model_validate(q, from_attributes=True).model_copy(
                update={
                    "accepted_answer": q.final_answer
                    or accepted
                    or (latest[-1].body if latest else None),
                    "answers": [a.body for a in latest],
                }
            )
        )
    return out


def open_questions_for_user(session: Session, user_id: UUID) -> list[QuestionSummary]:
    rows = session.scalars(
        select(Question)
        .where(Question.owner_id == user_id, Question.status == "open")
        .order_by(Question.due_date.nulls_last())
    )
    return [QuestionSummary.model_validate(q, from_attributes=True) for q in rows]


def answers_to_review(
    session: Session, user_id: UUID, requirement_owners: dict[UUID, UUID]
) -> list[QuestionSummary]:
    """Questions sent for review that this person confirms or reopens (see service.confirmer_of),
    among the given requirements (id -> owner)."""
    if not requirement_owners:
        return []
    rows = session.scalars(
        select(Question)
        .where(Question.requirement_id.in_(list(requirement_owners)), Question.status == "answered")
        .order_by(Question.updated_at)
    )
    mine = [
        q for q in rows if service.confirmer_of(q, requirement_owners[q.requirement_id]) == user_id
    ]
    answers = service.answers_for(session, [q.id for q in mine])
    return [
        QuestionSummary.model_validate(q, from_attributes=True).model_copy(
            update={"answered_at": max((a.created_at for a in answers.get(q.id, [])), default=None)}
        )
        for q in mine
    ]


def drafts_awaiting_review(session: Session, project_ids: Sequence[UUID] | None) -> int:
    stmt = select(func.count()).select_from(Question).where(Question.status == "draft")
    if project_ids is not None:
        stmt = stmt.where(Question.project_id.in_(list(project_ids)))
    return int(session.scalar(stmt) or 0)


def add_ai_questions(
    session: Session,
    actor: Actor,
    requirement_id: UUID,
    questions: Sequence[dict[str, Any]],
    *,
    agent_run_id: UUID,
) -> list[QuestionSummary]:
    """Store AI-drafted questions as drafts. They are sent only after a person reviews them,
    unless the template's AI authority explicitly allows sending without review."""
    from app.modules.identity import contracts as identity

    req = requirements.load_requirement(session, requirement_id)
    template = policies.get_template(session, req.template_id)
    existing = {q.text.strip().lower() for q in service.questions(session, requirement_id)}
    created = []
    for raw in questions:
        text = str(raw["text"]).strip()[:5000]
        if not text or text.lower() in existing:
            continue
        role = raw.get("suggested_role")
        owners = identity.users_with_project_role(session, req.project_id, role) if role else []
        q = service._new_question(
            session,
            actor,
            req,
            text=text,
            origin="ai",
            rationale=raw.get("rationale"),
            section=raw.get("section"),
            options=raw.get("options") or [],
            owner_id=owners[0].id if owners else None,
            suggested_role=role,
            mandatory=bool(raw.get("mandatory")),
            agent_run_id=agent_run_id,
            finding_id=raw.get("finding_id"),
        )
        if template.ai_authority.send_questions_without_review and q.owner_id:
            service._send(session, actor, req, q)
        created.append(q)
        existing.add(text.lower())
    if created:
        record_event(
            session,
            actor,
            action="question.ai_drafted",
            entity_type="requirement",
            entity_id=req.id,
            project_id=req.project_id,
            summary=f"{req.key}: {len(created)} AI-drafted questions",
            metadata={
                "agent_run_id": str(agent_run_id),
                "auto_sent": template.ai_authority.send_questions_without_review,
            },
        )
    return [QuestionSummary.model_validate(q, from_attributes=True) for q in created]


def confirmed_answers(session: Session, requirement_id: UUID) -> list[dict[str, str]]:
    """Each confirmed question with the one answer the owner confirmed."""
    return [
        {"question_key": q.key, "question": q.text, "answer": q.accepted_answer}
        for q in questions_with_answers(session, requirement_id)
        if q.status == "confirmed" and q.accepted_answer
    ]


class AnswerRecord(BaseModel):
    """A question whose final answer was confirmed, with who confirmed it."""

    key: str
    question: str
    answer: str
    section: str | None
    answered_by: UUID | None
    confirmed_by: UUID | None
    confirmed_at: datetime | None


class DecisionRecord(BaseModel):
    """A recorded decision, or a conflict a person dismissed with a reason."""

    key: str
    title: str
    decision: str
    rationale: str | None
    conflict: str | None
    decided_by: UUID
    decided_at: datetime


def answer_records(session: Session, requirement_id: UUID) -> list[AnswerRecord]:
    qs = [q for q in service.questions(session, requirement_id) if q.status == "confirmed"]
    answers = service.answers_for(session, [q.id for q in qs])
    out = []
    for q in qs:
        given = answers.get(q.id, [])
        used = next((a for a in given if a.is_accepted), given[-1] if given else None)
        text = q.final_answer or (used.body if used else None)
        if text:
            out.append(
                AnswerRecord(
                    key=q.key,
                    question=q.text,
                    answer=text,
                    section=q.section,
                    answered_by=used.author_id if used else q.owner_id,
                    confirmed_by=q.final_confirmed_by,
                    confirmed_at=q.final_confirmed_at,
                )
            )
    return out


def decision_records(session: Session, requirement_id: UUID) -> list[DecisionRecord]:
    conflicts = service.conflicts(session, requirement_id)
    titles = {c.id: c.title for c in conflicts}
    made = [
        DecisionRecord(
            key=d.key,
            title=d.title,
            decision=d.decision,
            rationale=d.rationale,
            conflict=titles.get(d.conflict_id) if d.conflict_id else None,
            decided_by=d.decided_by,
            decided_at=d.created_at,
        )
        for d in service.decisions(session, requirement_id)
    ]
    dismissed = [
        DecisionRecord(
            key="Conflict",
            title=c.title,
            decision="Dismissed",
            rationale=c.resolution_note,
            conflict=c.title,
            decided_by=c.updated_by,
            decided_at=c.updated_at,
        )
        for c in conflicts
        if c.status == "dismissed"
    ]
    return made + dismissed


def answer_warnings(session: Session, requirement_id: UUID) -> list[dict[str, Any]]:
    """What the Answer Checker raised before, so it does not raise it again."""
    keys = {q.id: q.key for q in service.questions(session, requirement_id)}
    return [
        {
            "kind": c.kind,
            "title": c.title,
            "status": c.status,
            "question_keys": [keys[i] for i in c.question_ids if i in keys],
        }
        for c in service.conflicts(session, requirement_id)
    ]


def store_answer_warnings(
    session: Session,
    actor: Actor,
    requirement_id: UUID,
    conflicts: Sequence[dict[str, Any]],
    undecided: Sequence[dict[str, Any]],
    *,
    agent_run_id: UUID,
) -> tuple[int, int, int]:
    """Store the Answer Checker's output as open warnings: (conflicts, undecided, skipped).

    A warning must point at confirmed questions, and a conflict at two or more of them. One
    raised before about the same questions is not raised again unless an answer was confirmed
    anew since; open warnings whose answers changed are closed, as this run replaces them."""
    req = requirements.load_requirement(session, requirement_id)
    questions = service.questions(session, requirement_id)
    confirmed = {q.key: q for q in questions if q.status == "confirmed"}
    current = {q.id: q for q in confirmed.values()}
    seen: set[tuple[str, frozenset[UUID]]] = set()
    for old in service.conflicts(session, requirement_id):
        changed = any(
            i not in current or (current[i].final_confirmed_at or old.created_at) > old.created_at
            for i in old.question_ids
        )
        if not changed:
            seen.add((old.kind, frozenset(old.question_ids)))
        elif old.origin == "ai" and old.status == "open":
            old.status, old.updated_by = "dismissed", actor.id
            old.resolution_note = "An answer changed, so the answers were checked again"
    stored = {"conflict": 0, "undecided": 0}
    skipped = 0
    for kind, raw in [("conflict", c) for c in conflicts] + [("undecided", u) for u in undecided]:
        if kind == "conflict":
            positions = [p for p in raw["positions"] if p["question_key"] in confirmed]
            about = list(dict.fromkeys(confirmed[p["question_key"]].id for p in positions))
        else:
            positions = []
            about = [confirmed[raw["question_key"]].id] if raw["question_key"] in confirmed else []
        if len(about) < (2 if kind == "conflict" else 1) or (kind, frozenset(about)) in seen:
            skipped += 1
            continue
        session.add(
            Conflict(
                requirement_id=req.id,
                project_id=req.project_id,
                kind=kind,
                title=str(raw["title"])[:200],
                description=str(raw["description"]),
                positions=[
                    {
                        "user_id": str(confirmed[p["question_key"]].owner_id or req.owner_id),
                        "question_key": p["question_key"],
                        "position": p["position"],
                    }
                    for p in positions
                ],
                question_ids=about,
                suggested_question=raw.get("follow_up_question"),
                origin="ai",
                agent_run_id=agent_run_id,
                # Compared with final_confirmed_at above, so the clock, not the transaction start.
                created_at=datetime.now(UTC),
                created_by=actor.id,
                updated_by=actor.id,
            )
        )
        stored[kind] += 1
    session.flush()
    return stored["conflict"], stored["undecided"], skipped


def decisions_text(session: Session, requirement_id: UUID) -> list[dict[str, str]]:
    return [
        {"key": d.key, "title": d.title, "decision": d.decision}
        for d in service.decisions(session, requirement_id)
    ]


def has_assignment(session: Session, requirement_id: UUID, user_id: UUID) -> bool:
    return bool(
        session.scalar(
            select(func.count())
            .select_from(Assignment)
            .where(
                Assignment.requirement_id == requirement_id,
                Assignment.user_id == user_id,
                Assignment.status == "assigned",
            )
        )
    )


open_question_counts = service.open_question_counts
run_reminders = service.run_reminders


def drafts_for_requirement(session: Session, requirement_id: UUID) -> int:
    stmt = (
        select(func.count())
        .select_from(Question)
        .where(Question.requirement_id == requirement_id, Question.status == "draft")
    )
    return int(session.scalar(stmt) or 0)


def reviewers(
    session: Session, requirement_id: UUID, approval_roles: Sequence[str]
) -> list[tuple[UUID, str]]:
    """Kept stakeholders who review the generated spec (responsibility Approve or Review), one
    entry per person on their first such role."""
    seen: set[UUID] = set()
    out = []
    for a in service.assignments(session, requirement_id):
        if a.status != "assigned" or a.user_id in seen:
            continue
        if service.responsibility(a.role, approval_roles) in (service.APPROVE, service.REVIEW):
            seen.add(a.user_id)
            out.append((a.user_id, a.role))
    return out


def add_reviewer_question(
    session: Session,
    actor: Actor,
    requirement_id: UUID,
    *,
    text: str,
    rationale: str,
    owner_id: UUID,
    due: date | None,
) -> QuestionSummary:
    """A reviewer reported a missing requirement: draft and send one mandatory question to the
    chosen stakeholder. Called by the workflows module for the reviewer's own review only."""
    req = requirements.load_requirement(session, requirement_id)
    service._member(session, owner_id, req)
    q = service._new_question(
        session,
        actor,
        req,
        text=text,
        origin="manual",
        rationale=rationale,
        owner_id=owner_id,
        due=due,
        mandatory=True,
    )
    # The reviewer who raised it judges whether the answer closes the gap.
    q.confirmer_id = actor.id
    service._send(session, actor, req, q)
    service._audit(
        session,
        actor,
        req,
        "question.created",
        "question",
        q.id,
        f"{q.key} raised by a reviewer as a missing requirement",
    )
    return QuestionSummary.model_validate(q, from_attributes=True)
