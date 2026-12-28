"""Agent run lifecycle: request (synchronous checks) -> execute (background) -> apply output as
suggestions. Every step is audited; failures are recorded on the run, never hidden."""

import hashlib
import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError, BusinessRuleError, ConflictError, NotFoundError
from app.modules.agents.context import gather, read_project_classification
from app.modules.agents.models import AgentConfig, AgentRun
from app.modules.agents.registry import AGENTS, AgentDefinition
from app.modules.ai_providers import contracts as ai
from app.modules.audit.contracts import record_event
from app.modules.identity import contracts as identity
from app.modules.identity.contracts import Permission
from app.modules.policies import contracts as policies
from app.modules.requirements import contracts as requirements
from app.modules.stakeholders import contracts as stakeholders
from app.modules.workflows import contracts as workflows
from app.shared.actor import Actor

logger = logging.getLogger("app.agents")


def definition(agent_key: str) -> AgentDefinition:
    agent = AGENTS.get(agent_key)
    if agent is None:
        raise NotFoundError("Agent not found")
    return agent


def is_enabled(session: Session, agent_key: str) -> bool:
    config = session.scalar(select(AgentConfig).where(AgentConfig.agent_key == agent_key))
    return config.is_enabled if config else True


# A queued or running run older than this is treated as abandoned.
STALE_AFTER = timedelta(minutes=5)


def request_run(session: Session, actor: Actor, agent_key: str, requirement_id: UUID) -> AgentRun:
    agent = definition(agent_key)
    req = requirements.get_requirement(session, actor, requirement_id)
    identity.require(session, actor, Permission.REQUIREMENT_ANALYZE, req.project_id)
    if not is_enabled(session, agent_key):
        raise BusinessRuleError(f"{agent.name} is disabled by an administrator")
    requirements.ensure_editable(session, req.id)
    template = policies.get_template(session, req.template_id)
    if agent.authority_flag and not getattr(template.ai_authority, agent.authority_flag):
        raise BusinessRuleError(
            f"Template {template.name} does not allow AI to "
            f"{agent.authority_flag.replace('_', ' ')}"
        )
    if agent_key == "answer_checker":
        if stakeholders.unconfirmed_questions(session, req.id):
            raise BusinessRuleError("Confirm every answer before checking them together")
        if not stakeholders.confirmed_answers(session, req.id):
            raise BusinessRuleError("There are no confirmed answers to check yet")
    busy = session.scalar(
        select(AgentRun).where(
            AgentRun.agent_key == agent_key,
            AgentRun.requirement_id == req.id,
            AgentRun.status.in_(("queued", "running")),
        )
    )
    if busy is not None and busy.created_at < datetime.now(UTC) - STALE_AFTER:
        # A worker died (process restart, crash) and left the run open: close it, audited.
        mark_failed(session, actor, busy.id, "Abandoned: no result within the time limit")
        busy = None
    if busy is not None:
        raise ConflictError(f"{agent.name} is already running for {req.key}")
    run = AgentRun(
        agent_key=agent_key,
        requirement_id=req.id,
        project_id=req.project_id,
        status="queued",
        prompt_version=agent.prompt_version,
        context_tools=list(agent.context_tools),
        created_by=actor.id,
        updated_by=actor.id,
    )
    session.add(run)
    session.flush()
    record_event(
        session,
        actor,
        action="agent.run_requested",
        entity_type="agent_run",
        entity_id=run.id,
        project_id=req.project_id,
        summary=f"{req.key}: {agent.name} run requested",
        metadata={
            "agent": agent_key,
            "prompt_version": agent.prompt_version,
            "context_tools": list(agent.context_tools),
        },
    )
    return run


def execute(session: Session, settings: Settings, actor: Actor, run_id: UUID) -> AgentRun:
    """Run the agent. Expected failures (blocked by policy, provider error, invalid output) are
    recorded on the run, and the gateway's usage row is kept for audit; only the applying of
    suggestions is rolled back."""
    run = session.get(AgentRun, run_id)
    if run is None:
        raise NotFoundError("Run not found")
    agent = definition(run.agent_key)
    run.status, run.started_at = "running", datetime.now(UTC)
    session.flush()

    def ask(system: str, prompt: str) -> ai.GenerationResult:
        return ai.execute(
            session,
            settings,
            actor,
            task_key=agent.task_key,
            step=agent.step,
            agent_key=agent.key,
            project_id=run.project_id,
            classification=read_project_classification(session, run.requirement_id),
            system=system,
            prompt=prompt,
            output_model=agent.output_model,
            agent_run_id=run.id,
        )

    ctx = gather(session, run.requirement_id, agent.context_tools)
    system, prompt = agent.build_prompt(ctx)
    run.input_hash = hashlib.sha256((system + prompt).encode()).hexdigest()
    try:
        result = ask(system, prompt)
        output = result.output
        if agent.key == "requirement_analyst":
            output = _ground(ctx, output)
        run.provider_kind, run.provider_name, run.model_id = (
            result.provider_kind,
            result.provider_name,
            result.model_id,
        )
        run.input_tokens, run.output_tokens, run.cost_usd = (
            result.input_tokens,
            result.output_tokens,
            result.cost_usd,
        )
        if agent.key == "requirement_engineer":
            output = _complete(run, agent, ctx, output, ask)
        with session.begin_nested():
            applied = APPLY[agent.key](session, actor, run, output)
    except AppError as exc:
        mark_failed(session, actor, run.id, exc.message)
        return run
    run.output, run.summary = output, f"{output.get('summary', '')} {applied}".strip()
    run.status, run.finished_at = "succeeded", datetime.now(UTC)
    session.flush()
    record_event(
        session,
        actor,
        action="agent.run_succeeded",
        entity_type="agent_run",
        entity_id=run.id,
        project_id=run.project_id,
        summary=f"{agent.name}: {run.summary[:300]}",
        metadata={
            "provider": result.provider_kind,
            "model": result.model_id,
            "input_hash": run.input_hash,
            "tokens": run.input_tokens + run.output_tokens,
            "fallback_used": result.fallback_used,
        },
    )
    return run


def mark_failed(session: Session, actor: Actor, run_id: UUID, error: str) -> None:
    run = session.get(AgentRun, run_id)
    if run is None:
        logger.warning("agent run not found when marking it failed", extra={"run_id": str(run_id)})
        return
    run.status, run.error, run.finished_at = "failed", error[:2000], datetime.now(UTC)
    session.flush()
    record_event(
        session,
        actor,
        action="agent.run_failed",
        entity_type="agent_run",
        entity_id=run.id,
        project_id=run.project_id,
        summary=f"{AGENTS[run.agent_key].name} failed: {error[:200]}",
    )


def execute_in_background(
    session_factory: Callable[[], Session], settings: Settings, actor: Actor, run_id: UUID
) -> None:
    """Own transaction: output is committed on success; on failure the partial work is rolled
    back and the failure is committed separately."""
    session = session_factory()
    try:
        execute(session, settings, actor, run_id)
        session.commit()
    except Exception as exc:
        session.rollback()
        message = (
            exc.message if isinstance(exc, AppError) else "Unexpected error while running the agent"
        )
        if not isinstance(exc, AppError):
            logger.exception("agent run failed", extra={"run_id": str(run_id)})
        failure = session_factory()
        try:
            mark_failed(failure, actor, run_id, message)
            failure.commit()
        finally:
            failure.close()
    finally:
        session.close()


# ---------------------------------------------------------------- grounding

# Findings about the existing system are only kept when they cite passages the agent was given.
EXISTING_SYSTEM = frozenset({"conflict", "duplicate", "impact", "reuse", "dependency"})


def _ground(ctx: dict[str, Any], output: dict[str, Any]) -> dict[str, Any]:
    """Keep an existing-system finding only if it cites at least one ref that was really in the
    context, and replace the refs with what the screen links to. A finding with no real source is
    dropped, together with the question drafted for it, so the agent cannot invent claims about
    the system. Other kinds carry no citations."""
    knowledge = ctx.get("read_project_knowledge") or {}
    code = ctx.get("read_code_index") or {}
    by_ref = {p["ref"]: p for p in knowledge.get("passages", [])}
    code_refs = {p["ref"]: p for p in code.get("passages", [])}
    findings: list[dict[str, Any]] = []
    moved: dict[int, int] = {}
    dropped = 0
    for i, f in enumerate(output["findings"]):
        cites: list[dict[str, Any]] = []
        if f["kind"] in EXISTING_SYSTEM:
            for ref in dict.fromkeys(f.get("citations") or []):
                c = code_refs.get(ref)
                if c:
                    cites.append(
                        {
                            "ref": ref,
                            "requirement_id": None,
                            "requirement_key": None,
                            "title": f"{c['repository']} @ {c['commit_sha'][:7]}",
                            "status": "code",
                            "document_id": None,
                            "repository_id": c["repository_id"],
                            "snapshot_id": c["snapshot_id"],
                            "path": c["path"],
                            "line": c["line"],
                            "commit_sha": c["commit_sha"],
                        }
                    )
                    continue
                p = by_ref.get(ref)
                if p:
                    cites.append(
                        {
                            "ref": ref,
                            "requirement_id": p["requirement_id"],
                            "requirement_key": p["requirement_key"],
                            "title": p.get("source") or p["requirement_title"],
                            "status": p["status"],
                            "document_id": p.get("document_id"),
                        }
                    )
            if not cites:
                dropped += 1
                continue
        moved[i] = len(findings)
        findings.append({**f, "citations": cites})
    questions = []
    for q in output["questions"]:
        idx = q.get("finding_index")
        if isinstance(idx, int) and 0 <= idx < len(output["findings"]):
            if idx not in moved:
                continue
            q = {**q, "finding_index": moved[idx]}
        questions.append(q)
    return {
        **output,
        "findings": findings,
        "questions": questions,
        "grounding": {
            "requirements_checked": knowledge.get("requirements_checked", 0),
            "documents_checked": knowledge.get("documents_checked", 0),
            "passages": len(by_ref) + len(code_refs),
            "code_repositories": len(code.get("repositories", [])),
            "code_passages": len(code_refs),
            "dropped_uncited": dropped,
            "answers_used": [a["question_key"] for a in ctx.get("read_confirmed_answers", [])],
        },
    }


# ---------------------------------------------------------------- functional requirement per story


def _stories_without_function(ctx: dict[str, Any], out: dict[str, Any]) -> list[dict[str, Any]]:
    """User stories, already stored or in this draft, that no functional requirement belongs to."""
    stored = [i for i in ctx["read_items"] if i["state"] != "rejected"]
    covered = {i["parent_key"] for i in stored if i["type"] == "functional_requirement"}
    covered |= {
        i.get("parent_ref")
        for i in out["items"]
        if i["item_type"] == "functional_requirement" and _body_of(i) is not None
    }
    stories = [
        {"ref": i["key"], "title": i["title"], "body": i["body"]}
        for i in stored
        if i["type"] == "user_story"
    ] + [
        {"ref": i["ref"], "title": i["title"], "body": i["body"]}
        for i in out["items"]
        if i["item_type"] == "user_story" and _body_of(i) is not None
    ]
    return [s for s in stories if s["ref"] not in covered]


def _complete(
    run: AgentRun,
    agent: AgentDefinition,
    ctx: dict[str, Any],
    out: dict[str, Any],
    ask: Callable[[str, str], ai.GenerationResult],
) -> dict[str, Any]:
    """Smaller models skip functional requirements even when told to write them. Ask once more,
    only for the stories left without one. If that fails, the first draft is still kept."""
    missing = _stories_without_function(ctx, out)
    if not missing:
        return out
    system, prompt = agent.build_prompt({**ctx, "stories_without_functional_requirement": missing})
    try:
        more = ask(
            f"{system}\nThis is a follow-up: the draft left the stories listed in "
            "stories_without_functional_requirement without one. Return ONLY "
            "functional_requirement items, at least one for each of those stories, with "
            "parent_ref set to the story's ref. Use only what the story, the description, the "
            "answers and the decisions say; never invent a number or a rule.",
            prompt,
        )
    except AppError as exc:
        logger.warning("functional requirement follow-up failed", extra={"reason": exc.message})
        return out
    run.input_tokens = (run.input_tokens or 0) + more.input_tokens
    run.output_tokens = (run.output_tokens or 0) + more.output_tokens
    run.cost_usd = (
        None if run.cost_usd is None or more.cost_usd is None else run.cost_usd + more.cost_usd
    )
    refs = {s["ref"] for s in missing}
    added = [
        {**i, "ref": f"followup-{n}"}
        for n, i in enumerate(more.output["items"])
        if i["item_type"] == "functional_requirement" and i.get("parent_ref") in refs
    ]
    return {**out, "items": [*out["items"], *added]}


# ---------------------------------------------------------------- apply output as suggestions


def _apply_analysis(session: Session, actor: Actor, run: AgentRun, out: dict[str, Any]) -> str:
    # A re-run must not repeat what an earlier run (or a person) already found.
    def same(kind: str, title: str | None, text: str) -> tuple[str, str]:
        return kind, (title or text).strip().lower()

    seen = {
        same(f.kind, f.title, f.text)
        for f in requirements.list_findings(session, run.requirement_id)
    }
    new: list[dict[str, Any]] = []
    position: dict[int, int] = {}
    for i, f in enumerate(out["findings"]):
        key = same(f["kind"], f.get("title"), f["text"])
        if key in seen:
            continue
        seen.add(key)
        position[i] = len(new)
        new.append(f)
    findings = requirements.add_findings(
        session, actor, run.requirement_id, new, origin="ai", agent_run_id=run.id
    )
    questions = []
    for q in out["questions"]:
        idx = q.get("finding_index")
        at = position.get(idx) if isinstance(idx, int) else None
        questions.append({**q, "finding_id": findings[at].id if at is not None else None})
    created = stakeholders.add_ai_questions(
        session, actor, run.requirement_id, questions, agent_run_id=run.id
    )
    workflows.analysis_completed(session, actor, run.requirement_id, run.id)
    return f"Stored {len(findings)} findings and {len(created)} draft questions for review."


def _apply_answer_check(session: Session, actor: Actor, run: AgentRun, out: dict[str, Any]) -> str:
    conflicts, undecided, skipped = stakeholders.store_answer_warnings(
        session,
        actor,
        run.requirement_id,
        out["conflicts"],
        out["undecided"],
        agent_run_id=run.id,
    )
    note = f" {skipped} invalid or already raised were skipped." if skipped else ""
    return f"Stored {conflicts} possible conflicts and {undecided} undecided points.{note}"


_DETAIL_TYPES = ("business_rule", "functional_requirement", "assumption")


def _as_detail(item_type: str, body: Any) -> dict[str, str] | None:
    """A {detail} body from a body whose fields are named otherwise, for detail-only types; a
    constraint that only lacks its category is kept as a business constraint."""
    if not isinstance(body, dict):
        return None
    if item_type == "constraint" and "category" not in body and isinstance(body.get("detail"), str):
        return {"category": "business", "detail": body["detail"]}
    if item_type not in _DETAIL_TYPES:
        return None
    text = " ".join(str(v).strip() for v in body.values() if isinstance(v, str) and v.strip())
    return {"detail": text} if text else None


def _body_of(raw: dict[str, Any]) -> dict[str, Any] | None:
    """The item's validated body, or None when it cannot be stored."""
    try:
        return requirements.validate_item_body(raw["item_type"], raw["body"])
    except ValidationError:
        # Models sometimes name the text field differently ("statement", "rule",
        # "description"). For types whose body is just {detail}, keep the text rather than
        # lose the item; anything else still fails validation and is skipped.
        repaired = _as_detail(raw["item_type"], raw["body"])
    try:
        return requirements.validate_item_body(raw["item_type"], repaired or {})
    except ValidationError:
        return None


def _apply_generation(session: Session, actor: Actor, run: AgentRun, out: dict[str, Any]) -> str:
    items: list[dict[str, Any]] = []
    index: dict[str, int] = {}
    skipped = 0
    # Stories from an earlier run (or a person) can get criteria and functional requirements too.
    stored = {
        i.key: i.id
        for i in requirements.list_items(session, run.requirement_id)
        if i.item_type == "user_story" and i.confirmation_state != "rejected"
    }
    # Stories first, so an item listed before its story still finds it.
    for raw in sorted(out["items"], key=lambda i: i["item_type"] != "user_story"):
        parent = raw.get("parent_ref")
        body = _body_of(raw)
        if body is None or (
            raw["item_type"] == "acceptance_criterion"
            and parent not in index
            and parent not in stored
        ):
            skipped += 1
            continue
        index[raw["ref"]] = len(items)
        items.append(
            {
                "item_type": raw["item_type"],
                "title": raw["title"],
                "body": body,
                "section": raw.get("section"),
                "confidence": raw.get("confidence"),
                "parent_ref": index.get(parent) if parent else None,
                "parent_id": stored.get(parent) if parent else None,
                "sources": raw.get("sources", []),
            }
        )
    created = requirements.add_generated_items(
        session, actor, run.requirement_id, items, origin="ai", agent_run_id=run.id
    )
    note = f" {skipped} invalid items were skipped." if skipped else ""
    return f"Stored {len(created)} draft items as AI suggestions.{note}"


def _apply_quality(session: Session, actor: Actor, run: AgentRun, out: dict[str, Any]) -> str:
    requirements.record_quality_report(
        session,
        actor,
        run.requirement_id,
        overall=out["overall_score"],
        dimensions=out["dimensions"],
        issues=out["issues"],
        agent_run_id=run.id,
    )
    return "Quality report recorded."


APPLY: dict[str, Callable[[Session, Actor, AgentRun, dict[str, Any]], str]] = {
    "requirement_analyst": _apply_analysis,
    "answer_checker": _apply_answer_check,
    "requirement_engineer": _apply_generation,
    "quality_checker": _apply_quality,
}
