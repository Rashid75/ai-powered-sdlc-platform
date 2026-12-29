from collections import Counter
from datetime import date, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel

from app.modules.identity import contracts as identity
from app.modules.identity.contracts import CurrentActor, Permission
from app.modules.policies import contracts as policies
from app.modules.requirements import contracts as requirements
from app.modules.stakeholders import contracts as stakeholders
from app.modules.workflows import contracts as workflows
from app.shared.db.session import DbSession

router = APIRouter(tags=["dashboard"])

UNCONFIRMED = ("draft", "ai_suggestion")


class Confirmer(BaseModel):
    user_id: UUID
    name: str
    roles: list[str]


class Confirmation(BaseModel):
    """What stands between the generated specification and sign-off, for the Generate screen."""

    total: int
    pending: int
    # People who can confirm at least one pending item: project members whose role allows
    # confirming, minus whoever started the AI run behind every item they could take. Those
    # involved in the requirement (owner, assigned stakeholders) come first; others only when
    # none of them can.
    people: list[Confirmer]
    min_quality_score: int


def _pending(items: list[requirements.ItemSummary]) -> list[requirements.ItemSummary]:
    return [i for i in items if i.confirmation_state in UNCONFIRMED]


def _confirmers(
    session: DbSession,
    req: requirements.RequirementSummary,
    pending: list[requirements.ItemSummary],
) -> list[Confirmer]:
    if not pending:
        return []
    allowed = identity.project_roles_with(Permission.REQUIREMENT_CONFIRM)
    involved = {req.owner_id, *stakeholders.assigned_user_ids(session, req.id)}
    found: list[tuple[bool, Confirmer]] = []
    for user, roles in identity.project_members(session, req.project_id):
        if not user.is_active or not set(roles) & allowed:
            continue
        if all(i.origin == "ai" and i.created_by == user.id for i in pending):
            continue
        found.append(
            (user.id in involved, Confirmer(user_id=user.id, name=user.display_name, roles=roles))
        )
    return [c for near, c in found if near] or [c for _, c in found]


@router.get("/requirements/{requirement_id}/confirmation")
def confirmation(requirement_id: UUID, actor: CurrentActor, session: DbSession) -> Confirmation:
    req = requirements.get_requirement(session, actor, requirement_id)
    items = requirements.list_items(session, req.id)
    pending = _pending(items)
    return Confirmation(
        total=len(items),
        pending=len(pending),
        people=_confirmers(session, req, pending),
        min_quality_score=policies.get_template(session, req.template_id).min_quality_score,
    )


class Task(BaseModel):
    kind: Literal[
        "answer_question",
        "review_answer",
        "review",
        "sign_off",
        "review_drafts",
        "confirm_items",
        "fix_changes",
    ]
    title: str
    requirement_id: UUID
    requirement_key: str
    requirement_title: str
    link: str
    due_date: date | None = None
    # For a task about one question: its key, who answered it and when.
    question_key: str | None = None
    answered_by: str | None = None
    answered_at: datetime | None = None


class Tasks(BaseModel):
    total: int
    items: list[Task]


class Row(BaseModel):
    id: UUID
    key: str
    title: str
    stage: str
    status: str
    completeness: int
    quality: int | None
    updated_at: datetime


class Dashboard(BaseModel):
    total: int
    by_stage: dict[str, int]
    by_status: dict[str, int]
    awaiting_sign_off: int
    approved: int
    question_drafts_to_review: int
    average_completeness: int
    recent: list[Row]


@router.get("/me/tasks")
def my_tasks(actor: CurrentActor, session: DbSession) -> Tasks:
    questions = stakeholders.open_questions_for_user(session, actor.id)
    reviews = workflows.pending_reviews_for_user(session, actor.id)
    visible = requirements.requirements_for_projects(
        session, identity.accessible_project_ids(session, actor)
    )
    owned = [r for r in visible if r.owner_id == actor.id]
    reqs = requirements.requirements_by_ids(
        session, [q.requirement_id for q in questions] + [r.requirement_id for r in reviews]
    )
    tasks: list[Task] = []
    for r in reviews:
        req = reqs.get(r.requirement_id)
        if req:
            role = r.role.replace("_", " ")
            tasks.append(
                Task(
                    kind="review",
                    requirement_id=req.id,
                    requirement_key=req.key,
                    requirement_title=req.title,
                    title=f"Review {req.key} v{r.version_label} as {role}",
                    link=f"/requirements/{req.id}?tab=validate",
                )
                if r.kind == "review"
                else Task(
                    kind="sign_off",
                    requirement_id=req.id,
                    requirement_key=req.key,
                    requirement_title=req.title,
                    title=f"Sign off {req.key} v{r.version_label} as {role}",
                    link=f"/requirements/{req.id}?tab=approve",
                )
            )
    for q in questions:
        req = reqs.get(q.requirement_id)
        if req:
            tasks.append(
                Task(
                    kind="answer_question",
                    requirement_id=req.id,
                    requirement_key=req.key,
                    requirement_title=req.title,
                    title=f"{q.key}: {q.text[:140]}",
                    due_date=q.due_date,
                    question_key=q.key,
                    link=f"/requirements/{req.id}?tab=questions&q={q.id}",
                )
            )
    # Answers sent for review wait for the person who confirms them. The due date was for answering,
    # so it does not make the review overdue.
    editable = {r.id: r for r in visible if not r.is_locked and r.status != "rejected"}
    to_review = stakeholders.answers_to_review(
        session, actor.id, {r.id: r.owner_id for r in editable.values()}
    )
    authors = identity.get_users(session, [q.owner_id for q in to_review if q.owner_id])
    for q in to_review:
        req = editable[q.requirement_id]
        author = authors.get(q.owner_id) if q.owner_id else None
        whose = f"{author.display_name}'s answer" if author else "the answer"
        tasks.append(
            Task(
                kind="review_answer",
                requirement_id=req.id,
                requirement_key=req.key,
                requirement_title=req.title,
                title=f"Review {whose} to {q.key}: {q.text[:140]}",
                link=stakeholders.question_link(req.id, q.id),
                question_key=q.key,
                answered_by=author.display_name if author else None,
                answered_at=q.answered_at,
            )
        )
    for req in owned:
        if req.status == "changes_requested":
            tasks.append(
                Task(
                    kind="fix_changes",
                    requirement_id=req.id,
                    requirement_key=req.key,
                    requirement_title=req.title,
                    title=f"{req.key}: changes requested by a reviewer",
                    # The checklist is on Generate; elsewhere open the current stage.
                    link=f"/requirements/{req.id}"
                    + ("?tab=generate" if req.stage == "generation" else ""),
                )
            )
        drafts = stakeholders.drafts_for_requirement(session, req.id)
        if drafts:
            tasks.append(
                Task(
                    kind="review_drafts",
                    requirement_id=req.id,
                    requirement_key=req.key,
                    requirement_title=req.title,
                    title=f"{req.key}: {drafts} AI-drafted questions to review",
                    link=f"/requirements/{req.id}?tab=questions",
                )
            )
    # Confirming AI items goes to the people who can do it (not whoever ran the AI), so the
    # task may land on someone who does not own the requirement.
    for req in visible:
        if req.is_locked or req.status in ("in_review", "approved", "rejected"):
            continue
        pending = _pending(requirements.list_items(session, req.id))
        if pending and any(c.user_id == actor.id for c in _confirmers(session, req, pending)):
            mine = sum(1 for i in pending if not (i.origin == "ai" and i.created_by == actor.id))
            tasks.append(
                Task(
                    kind="confirm_items",
                    requirement_id=req.id,
                    requirement_key=req.key,
                    requirement_title=req.title,
                    title=f"{req.key}: {mine} items for you to confirm",
                    link=f"/requirements/{req.id}?tab=generate",
                )
            )
    return Tasks(total=len(tasks), items=tasks)


@router.get("/dashboard")
def dashboard(actor: CurrentActor, session: DbSession) -> Dashboard:
    project_ids = identity.accessible_project_ids(session, actor)
    reqs = requirements.requirements_for_projects(session, project_ids)
    recent = []
    for r in reqs[:10]:
        q = requirements.latest_quality(session, r.id)
        recent.append(
            Row(
                id=r.id,
                key=r.key,
                title=r.title,
                stage=r.stage,
                status=r.status,
                completeness=r.completeness,
                quality=q.overall_score if q else None,
                updated_at=r.updated_at,
            )
        )
    return Dashboard(
        total=len(reqs),
        by_stage=dict(Counter(r.stage for r in reqs)),
        by_status=dict(Counter(r.status for r in reqs)),
        awaiting_sign_off=sum(1 for r in reqs if r.status == "in_review"),
        approved=sum(1 for r in reqs if r.status == "approved"),
        question_drafts_to_review=stakeholders.drafts_awaiting_review(session, project_ids),
        average_completeness=round(sum(r.completeness for r in reqs) / len(reqs)) if reqs else 0,
        recent=recent,
    )
