import re
from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import BusinessRuleError, NotFoundError, ValidationFailedError
from app.modules.audit.contracts import record_event
from app.modules.identity import contracts as identity
from app.modules.identity.contracts import Permission
from app.modules.integrations.jira import JiraClient, LiveJira, SimulatedJira
from app.modules.integrations.models import ExternalLink, JiraConnection, SyncJob, SyncJobItem
from app.modules.projects import contracts as projects
from app.modules.requirements import contracts as requirements
from app.shared import secrets
from app.shared.actor import Actor


def connection(session: Session, project_id: UUID) -> JiraConnection | None:
    return session.scalar(select(JiraConnection).where(JiraConnection.project_id == project_id))


def save_connection(
    session: Session, actor: Actor, project_id: UUID, values: dict[str, Any]
) -> JiraConnection:
    projects.get_visible_project(session, actor, project_id)
    identity.require(session, actor, Permission.INTEGRATION_MANAGE, project_id)
    conn = connection(session, project_id)
    if conn is None:
        conn = JiraConnection(project_id=project_id, created_by=actor.id, updated_by=actor.id)
        session.add(conn)
    before = {k: getattr(conn, k, None) for k in values}
    for k, v in values.items():
        setattr(conn, k, v)
    if conn.mode == "live":
        missing = [f for f in ("base_url", "account_email", "secret_ref") if not getattr(conn, f)]
        if missing:
            raise ValidationFailedError(f"Live mode requires: {', '.join(missing)}")
        if not str(conn.base_url).startswith("https://"):
            raise ValidationFailedError("The Jira URL must use https")
        if not secrets.valid_ref(str(conn.secret_ref)):
            raise ValidationFailedError("secret_ref must be UPPER_SNAKE_CASE")
    conn.updated_by = actor.id
    session.flush()
    record_event(
        session,
        actor,
        action="jira.connection_saved",
        entity_type="jira_connection",
        entity_id=conn.id,
        project_id=project_id,
        summary=f"Jira connection saved ({conn.mode})",
        changes={
            k: {"from": before[k], "to": getattr(conn, k)}
            for k in values
            if before[k] != getattr(conn, k)
        },
    )
    return conn


def _client(session: Session, conn: JiraConnection) -> JiraClient:
    if conn.mode == "live":
        return LiveJira(
            str(conn.base_url),
            conn.jira_project_key,
            str(conn.account_email),
            secrets.resolve_for(conn.secret_ref, str(conn.base_url)),
        )
    prefix = f"{conn.jira_project_key}-"
    keys = session.scalars(
        select(ExternalLink.external_key).where(
            ExternalLink.project_id == conn.project_id, ExternalLink.external_key.like(f"{prefix}%")
        )
    )
    numbers = [int(m.group(1)) for k in keys if (m := re.match(rf"^{re.escape(prefix)}(\d+)$", k))]
    return SimulatedJira(conn.jira_project_key, max(numbers, default=99) + 1)


def _enabled(session: Session, project_id: UUID) -> JiraConnection:
    conn = connection(session, project_id)
    if conn is None or not conn.is_enabled:
        raise BusinessRuleError("Jira is not connected for this project")
    return conn


def _link(
    session: Session, system: str, *, item_id: UUID | None, requirement_id: UUID
) -> ExternalLink | None:
    stmt = select(ExternalLink).where(ExternalLink.system == system)
    stmt = (
        stmt.where(ExternalLink.item_id == item_id)
        if item_id
        else stmt.where(
            ExternalLink.item_id.is_(None), ExternalLink.requirement_id == requirement_id
        )
    )
    return session.scalar(stmt)


def _story_text(item: requirements.ItemSummary, criteria: list[requirements.ItemSummary]) -> str:
    b = item.body
    lines = [
        f"As a {b.get('as_a', '')}, I want {b.get('i_want', '')}, so that {b.get('so_that', '')}.",
        "",
        "Acceptance criteria:",
    ]
    lines += [
        f"- {c.key}: Given {c.body.get('given', '')}, when {c.body.get('when', '')}, "
        f"then {c.body.get('then', '')}."
        for c in criteria
    ]
    lines += ["", f"Source: AI SDLC Platform {item.key}"]
    return "\n".join(lines)


def sync(session: Session, actor: Actor, requirement_id: UUID) -> SyncJob:
    """Push the approved baseline: one epic for the requirement and one story per user story.
    Re-running is safe: linked issues are reused and only failed items are retried."""
    req = requirements.get_requirement(session, actor, requirement_id)
    identity.require(session, actor, Permission.INTEGRATION_SYNC, req.project_id)
    if req.status != "approved" or not req.is_locked:
        raise BusinessRuleError("Only an approved, locked baseline can be sent to Jira")
    conn = _enabled(session, req.project_id)
    version = requirements.current_version(session, req.id)
    job = session.scalar(
        select(SyncJob).where(
            SyncJob.requirement_id == req.id, SyncJob.version_label == version.label
        )
    )
    items = requirements.list_items(session, req.id)
    stories = [i for i in items if i.item_type == "user_story"]
    if job is None:
        job = SyncJob(
            project_id=req.project_id,
            requirement_id=req.id,
            version_label=version.label,
            content_hash=version.content_hash,
            status="running",
            attempts=1,
            created_by=actor.id,
            updated_by=actor.id,
        )
        session.add(job)
        session.flush()
        session.add(
            SyncJobItem(
                job_id=job.id,
                item_id=None,
                kind="epic",
                title=f"{req.key} {req.title}"[:300],
                created_by=actor.id,
                updated_by=actor.id,
            )
        )
        for s in stories:
            session.add(
                SyncJobItem(
                    job_id=job.id,
                    item_id=s.id,
                    kind="story",
                    title=f"{s.key} {s.title}"[:300],
                    created_by=actor.id,
                    updated_by=actor.id,
                )
            )
        session.flush()
    elif job.status == "succeeded":
        return job
    else:
        job.attempts += 1
        job.status = "running"
    client = _client(session, conn)
    rows = list(
        session.scalars(
            select(SyncJobItem).where(SyncJobItem.job_id == job.id).order_by(SyncJobItem.kind)
        )
    )  # 'epic' sorts before 'story'
    by_id = {i.id: i for i in items}
    epic_key: str | None = None
    for row in rows:
        if row.status in ("created", "linked"):
            if row.kind == "epic":
                epic_key = row.external_key
            continue
        existing = _link(session, "jira", item_id=row.item_id, requirement_id=req.id)
        if existing is not None:
            row.status, row.external_key = "linked", existing.external_key
            if row.kind == "epic":
                epic_key = existing.external_key
            continue
        if row.kind == "story" and epic_key is None:
            row.status, row.error = "failed", "The epic was not created"
            continue
        row.attempts += 1
        try:
            if row.kind == "epic":
                key, url = client.create_issue(
                    conn.epic_issue_type,
                    f"{req.key} {req.title}",
                    f"{req.description}\n\nApproved baseline v{version.label} "
                    f"(hash {version.content_hash[:12]})",
                    None,
                )
                epic_key = key
            else:
                item = by_id.get(row.item_id) if row.item_id else None
                if item is None:
                    raise BusinessRuleError("The story no longer exists")
                criteria = [i for i in items if i.parent_id == item.id]
                key, url = client.create_issue(
                    conn.story_issue_type,
                    f"{item.key} {item.title}",
                    _story_text(item, criteria),
                    epic_key,
                )
        except BusinessRuleError as exc:
            row.status, row.error = "failed", exc.message
            continue
        session.add(
            ExternalLink(
                project_id=req.project_id,
                requirement_id=req.id,
                item_id=row.item_id,
                external_key=key,
                url=url,
                direction="pushed",
                created_by=actor.id,
                updated_by=actor.id,
            )
        )
        if row.item_id:
            requirements.add_external_trace(session, actor, req.id, row.item_id, key)
        row.status, row.external_key, row.error = "created", key, None
        session.flush()
    failed = sum(1 for r in rows if r.status == "failed")
    done = len(rows) - failed
    job.status = "succeeded" if not failed else ("partial" if done else "failed")
    job.summary = f"{done}/{len(rows)} issues created or linked" + (
        f", {failed} failed" if failed else ""
    )
    job.updated_by = actor.id
    session.flush()
    record_event(
        session,
        actor,
        action="jira.sync",
        entity_type="sync_job",
        entity_id=job.id,
        project_id=req.project_id,
        summary=f"{req.key} v{version.label}: {job.summary}",
        metadata={
            "mode": conn.mode,
            "attempt": job.attempts,
            "keys": [r.external_key for r in rows if r.external_key],
        },
    )
    return job


def import_issues(
    session: Session,
    actor: Actor,
    project_id: UUID,
    issues: Sequence[dict[str, str]],
    keys: Sequence[str],
) -> dict[str, list[str]]:
    """Create draft requirements from Jira issues. An issue already linked anywhere is skipped."""
    projects.ensure_active(session, actor, project_id)
    identity.require(session, actor, Permission.INTEGRATION_SYNC, project_id)
    conn = _enabled(session, project_id)
    if conn.mode == "live":
        client = _client(session, conn)
        issues = [*issues, *[client.get_issue(k) for k in keys]]
    elif keys:
        raise ValidationFailedError("Simulated mode: provide issue content, not only keys")
    result: dict[str, list[str]] = {"created": [], "skipped": []}
    for issue in issues:
        key = issue["key"].strip().upper()
        if session.scalar(
            select(ExternalLink).where(
                ExternalLink.system == "jira", ExternalLink.external_key == key
            )
        ):
            result["skipped"].append(key)
            continue
        kind = "bug_fix" if issue.get("issue_type", "").lower() == "bug" else "new_feature"
        summary = issue.get("summary") or key
        req = requirements.create_requirement(
            session,
            actor,
            project_id,
            title=f"{summary}"[:200].ljust(3, "."),
            description=(issue.get("description") or summary)[:20000],
            requirement_type=kind,
            intake_channel="jira",
        )
        session.add(
            ExternalLink(
                project_id=project_id,
                requirement_id=req.id,
                item_id=None,
                external_key=key,
                direction="imported",
                created_by=actor.id,
                updated_by=actor.id,
            )
        )
        session.flush()
        result["created"].append(req.key)
    record_event(
        session,
        actor,
        action="jira.import",
        entity_type="project",
        entity_id=project_id,
        project_id=project_id,
        summary=(
            f"Jira import: {len(result['created'])} created, "
            f"{len(result['skipped'])} duplicates skipped"
        ),
        metadata=result,
    )
    return result


def links_for(session: Session, requirement_id: UUID) -> list[ExternalLink]:
    return list(
        session.scalars(select(ExternalLink).where(ExternalLink.requirement_id == requirement_id))
    )


def jobs_for(session: Session, requirement_id: UUID) -> list[SyncJob]:
    return list(
        session.scalars(
            select(SyncJob)
            .where(SyncJob.requirement_id == requirement_id)
            .order_by(SyncJob.created_at.desc())
        )
    )


def job_items(session: Session, job_id: UUID) -> list[SyncJobItem]:
    return list(session.scalars(select(SyncJobItem).where(SyncJobItem.job_id == job_id)))


def get_job(session: Session, actor: Actor, job_id: UUID) -> SyncJob:
    job = session.get(SyncJob, job_id)
    if job is None or not identity.has_permission(
        session, actor, Permission.PROJECT_VIEW, job.project_id
    ):
        raise NotFoundError("Sync job not found")
    return job
