from collections import Counter
from datetime import date, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel

from app.modules.identity import contracts as identity
from app.modules.identity.contracts import CurrentActor
from app.modules.requirements import contracts as requirements
from app.modules.stakeholders import contracts as stakeholders
from app.modules.workflows import contracts as workflows
from app.shared.db.session import DbSession

router = APIRouter(tags=["dashboard"])


class Task(BaseModel):
    kind: Literal[
        "answer_question", "review", "sign_off", "review_drafts", "confirm_items", "fix_changes"
    ]
    title: str
    requirement_id: UUID
    requirement_key: str
    requirement_title: str
    link: str
    due_date: date | None = None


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
    owned = [
        r
        for r in requirements.requirements_for_projects(
            session, identity.accessible_project_ids(session, actor)
        )
        if r.owner_id == actor.id
    ]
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
                    link=f"/requirements/{req.id}?tab=questions",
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
                    link=f"/requirements/{req.id}?tab=approval",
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
        pending = sum(
            1
            for i in requirements.list_items(session, req.id)
            if i.confirmation_state in ("draft", "ai_suggestion")
        )
        if pending and not req.is_locked:
            tasks.append(
                Task(
                    kind="confirm_items",
                    requirement_id=req.id,
                    requirement_key=req.key,
                    requirement_title=req.title,
                    title=f"{req.key}: {pending} items awaiting confirmation",
                    link=f"/requirements/{req.id}?tab=items",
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
