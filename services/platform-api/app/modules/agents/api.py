from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Request, status
from sqlalchemy import select

from app.core.config import Settings, get_settings
from app.core.errors import NotFoundError
from app.modules.agents import runner
from app.modules.agents.models import AgentConfig, AgentRun, Evaluation
from app.modules.agents.registry import AGENTS
from app.modules.agents.schemas import (
    AgentInfo,
    AgentToggle,
    AnalysisFinding,
    AnalysisGrounding,
    AnalysisProfile,
    AnalysisQuestions,
    AnalysisRun,
    AnalysisView,
    Citation,
    EvaluationIn,
    RunDetailOut,
    RunOut,
    RunRequest,
    SimilarRequirement,
)
from app.modules.audit.contracts import record_event
from app.modules.documents import contracts as documents
from app.modules.identity import contracts as identity
from app.modules.identity.contracts import CurrentActor, Permission
from app.modules.policies import contracts as policies
from app.modules.requirements import contracts as requirements
from app.modules.stakeholders import contracts as stakeholders
from app.shared.db.session import DbSession

router = APIRouter(tags=["agents"])


@router.get("/agents")
def list_agents(actor: CurrentActor, session: DbSession) -> list[AgentInfo]:
    return [
        AgentInfo(
            key=a.key,
            name=a.name,
            description=a.description,
            task=a.task_key,
            prompt_version=a.prompt_version,
            context_tools=list(a.context_tools),
            authority_flag=a.authority_flag,
            is_enabled=runner.is_enabled(session, a.key),
        )
        for a in AGENTS.values()
    ]


@router.patch("/admin/agents/{agent_key}")
def toggle_agent(
    agent_key: str, data: AgentToggle, actor: CurrentActor, session: DbSession
) -> AgentInfo:
    identity.require(session, actor, Permission.AI_CONFIGURE)
    agent = runner.definition(agent_key)
    config = session.scalar(select(AgentConfig).where(AgentConfig.agent_key == agent_key))
    if config is None:
        config = AgentConfig(agent_key=agent_key, created_by=actor.id, updated_by=actor.id)
        session.add(config)
    config.is_enabled, config.notes, config.updated_by = data.is_enabled, data.notes, actor.id
    session.flush()
    record_event(
        session,
        actor,
        action="agent.config_changed",
        entity_type="agent",
        entity_id=config.id,
        summary=f"{agent.name} {'enabled' if data.is_enabled else 'disabled'}",
        metadata={"notes": data.notes},
    )
    return next(a for a in list_agents(actor, session) if a.key == agent_key)


@router.post("/requirements/{requirement_id}/agent-runs", status_code=status.HTTP_202_ACCEPTED)
def start_run(
    requirement_id: UUID,
    data: RunRequest,
    request: Request,
    background: BackgroundTasks,
    actor: CurrentActor,
    session: DbSession,
    settings: Annotated[Settings, Depends(get_settings)],
) -> RunOut:
    run = runner.request_run(session, actor, data.agent_key, requirement_id)
    out = RunOut.model_validate(run)
    # Commit now: background tasks may start before the request session's teardown commits,
    # and the worker uses its own session, which must be able to see the queued run.
    session.commit()
    background.add_task(
        runner.execute_in_background, request.app.state.session_factory, settings, actor, run.id
    )
    return out


@router.get("/requirements/{requirement_id}/analysis")
def analysis(requirement_id: UUID, actor: CurrentActor, session: DbSession) -> AnalysisView:
    """The AI analysis screen: latest analyst run, its summary and profile, open findings by kind,
    similar earlier requirements and the draft questions waiting for review. Read-only."""
    req = requirements.get_requirement(session, actor, requirement_id)
    template = policies.get_template(session, req.template_id)
    run = session.scalars(
        select(AgentRun)
        .where(
            AgentRun.requirement_id == requirement_id,
            AgentRun.agent_key == "requirement_analyst",
        )
        .order_by(AgentRun.created_at.desc(), AgentRun.id.desc())
        .limit(1)
    ).first()
    output = (run.output or {}) if run else {}
    profile = output.get("profile") or {}
    questions = stakeholders.questions_with_answers(session, requirement_id)
    keys = {q.id: q.key for q in questions}
    drafts = [q for q in questions if q.status == "draft"]
    titles = {s.key: s.title for s in template.mandatory_sections}
    sections = sorted(
        {titles.get(q.section, q.section.replace("_", " ")) for q in drafts if q.section}
    )
    # Answers confirmed after the latest run are not in its findings yet: offer a re-run.
    grounding = output.get("grounding")
    confirmed = {q.key for q in questions if q.status == "confirmed" and q.accepted_answer}
    return AnalysisView(
        grounding=AnalysisGrounding(
            requirements_checked=grounding.get("requirements_checked", 0),
            documents_checked=grounding.get("documents_checked", 0),
            passages=grounding.get("passages", 0),
            code_repositories=grounding.get("code_repositories", 0),
            code_passages=grounding.get("code_passages", 0),
            new_answers=len(confirmed - set(grounding.get("answers_used", []))),
        )
        if run and run.status == "succeeded" and isinstance(grounding, dict)
        else None,
        run=AnalysisRun(
            id=run.id,
            status=run.status,
            summary=output.get("summary") or run.summary,
            error=run.error,
            provider_kind=run.provider_kind,
            model_id=run.model_id,
            prompt_version=run.prompt_version,
            created_at=run.created_at,
            finished_at=run.finished_at,
            # The submission itself plus every extracted source document.
            sources=1 + documents.extracted_document_count(session, requirement_id),
        )
        if run
        else None,
        profile=AnalysisProfile(
            type=template.name,
            impact=profile.get("impact"),
            impact_reason=profile.get("impact_reason"),
            systems=list(profile.get("systems", [])),
            similar=[
                SimilarRequirement(id=r.id, key=r.key, title=r.title)
                for r in requirements.similar_requirements(session, requirement_id, limit=1)
            ],
        ),
        findings=[
            AnalysisFinding(
                id=f.id,
                kind=f.kind,
                title=f.title,
                text=f.text,
                severity=f.severity,
                question_id=f.question_id,
                question_key=keys.get(f.question_id) if f.question_id else None,
                citations=[Citation.model_validate(c) for c in f.citations],
            )
            for f in requirements.list_findings(session, requirement_id, open_only=True)
        ],
        questions=AnalysisQuestions(
            drafts=len(drafts),
            mandatory=sum(1 for q in drafts if q.is_mandatory),
            optional=sum(1 for q in drafts if not q.is_mandatory),
            sections=sections,
        ),
    )


@router.get("/requirements/{requirement_id}/agent-runs")
def list_runs(requirement_id: UUID, actor: CurrentActor, session: DbSession) -> list[RunOut]:
    requirements.get_requirement(session, actor, requirement_id)
    rows = session.scalars(
        select(AgentRun)
        .where(AgentRun.requirement_id == requirement_id)
        .order_by(AgentRun.created_at.desc(), AgentRun.id.desc())
        .limit(100)
    )
    return [RunOut.model_validate(r) for r in rows]


def _visible_run(session: DbSession, actor: CurrentActor, run_id: UUID) -> AgentRun:
    run = session.get(AgentRun, run_id)
    if run is None or not identity.has_permission(
        session, actor, Permission.PROJECT_VIEW, run.project_id
    ):
        raise NotFoundError("Run not found")
    return run


@router.get("/agent-runs/{run_id}")
def get_run(run_id: UUID, actor: CurrentActor, session: DbSession) -> RunDetailOut:
    return RunDetailOut.model_validate(_visible_run(session, actor, run_id))


@router.post("/agent-runs/{run_id}/evaluations", status_code=status.HTTP_201_CREATED)
def evaluate(
    run_id: UUID, data: EvaluationIn, actor: CurrentActor, session: DbSession
) -> dict[str, object]:
    run = _visible_run(session, actor, run_id)
    ev = Evaluation(run_id=run.id, rating=data.rating, comment=data.comment, created_by=actor.id)
    session.add(ev)
    session.flush()
    record_event(
        session,
        actor,
        action="agent.run_evaluated",
        entity_type="agent_run",
        entity_id=run.id,
        project_id=run.project_id,
        summary=f"{AGENTS[run.agent_key].name} run rated {data.rating}/5",
    )
    return {"id": ev.id, "rating": ev.rating}
