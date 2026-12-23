"""Connecting GitHub repositories to a project and analysing their commits.

Storage policy: file contents are read from the commit archive, checked, redacted and processed in
memory, then discarded. Only metadata is stored (see models.py). The archive itself is a temporary
file that is closed, and so deleted, however processing ends.

Only people who manage the project connect, analyse or disconnect; every project member can see
what is connected and which files were analysed. Nothing here calls an AI model."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import (
    BusinessRuleError,
    ConflictError,
    NotFoundError,
    ValidationFailedError,
)
from app.modules.audit.contracts import record_event
from app.modules.code_sources import analysis, installations
from app.modules.code_sources.analysis import ProviderFactory, credentials_of, git_blob_sha
from app.modules.code_sources.github import (
    GitHubProvider,
    parse_repository,
    valid_ref,
)
from app.modules.code_sources.installations import RecordedError
from app.modules.code_sources.models import Dependency, Repository, Snapshot, SnapshotFile, Symbol
from app.modules.code_sources.provider import (
    Credentials,
    InstallationRevokedError,
    ProviderAccessError,
    RepoRef,
    RepositoryProvider,
)
from app.modules.code_sources.schemas import RepositoryConnect
from app.modules.identity import contracts as identity
from app.modules.identity.contracts import Permission
from app.modules.projects import contracts as projects
from app.shared.actor import Actor

__all__ = ["ProviderFactory", "git_blob_sha"]

# Kept as a name for readability at call sites: a failure that was recorded.
AnalysisFailed = RecordedError


def default_provider(settings: Settings, credentials: Credentials) -> RepositoryProvider:
    return GitHubProvider.from_settings(settings, credentials)


def _now() -> datetime:
    return datetime.now(UTC)


def _visible_repository(session: Session, actor: Actor, repository_id: UUID) -> Repository:
    repo = session.get(Repository, repository_id)
    if repo is None or not identity.has_permission(
        session, actor, Permission.PROJECT_VIEW, repo.project_id
    ):
        raise NotFoundError("Repository not found")
    return repo


def _visible_snapshot(session: Session, actor: Actor, snapshot_id: UUID) -> Snapshot:
    snap = session.get(Snapshot, snapshot_id)
    if snap is None or not identity.has_permission(
        session, actor, Permission.PROJECT_VIEW, snap.project_id
    ):
        raise NotFoundError("Analysis not found")
    return snap


def _require_manage(session: Session, actor: Actor, project_id: UUID) -> None:
    projects.ensure_active(session, actor, project_id)
    identity.require(session, actor, Permission.PROJECT_MANAGE, project_id)


# ---------------------------------------------------------------- connect / analyse / disconnect


def connect(
    session: Session,
    settings: Settings,
    actor: Actor,
    project_id: UUID,
    data: RepositoryConnect,
    provider_factory: ProviderFactory = default_provider,
) -> tuple[Repository, Snapshot]:
    """Connect a GitHub repository to the project, through a GitHub App installation linked to
    it, and queue its first analysis. Access, the repository and the branch are checked now, so
    mistakes are reported at once; the reading happens in the background (run the returned
    analysis with analysis.run_in_background). Who may use the installation was checked on
    GitHub when it was linked to the project."""
    _require_manage(session, actor, project_id)
    ref = parse_repository(data.repository, settings.github_web_host)
    if data.branch and not valid_ref(data.branch):
        raise ValidationFailedError("That is not a valid branch name")
    credentials = _connect_credentials(session, project_id, data)
    with provider_factory(settings, credentials) as client:
        info = client.get_repository(ref)
        existing = session.scalar(
            select(Repository).where(
                Repository.project_id == project_id,
                Repository.github_id == info.github_id,
                Repository.status != "disconnected",
            )
        )
        if existing is not None:
            raise ConflictError(f"{info.full_name} is already connected to this project")
        repo = Repository(
            project_id=project_id,
            provider=client.name,
            github_id=info.github_id,
            owner=info.owner,
            name=info.name,
            full_name=info.full_name,
            visibility=info.visibility,
            auth_method=credentials.method,
            installation_id=credentials.installation_id,
            default_branch=info.default_branch,
            tracked_branch=data.branch or info.default_branch,
            status="connected",
            created_by=actor.id,
            updated_by=actor.id,
        )
        session.add(repo)
        session.flush()
        record_event(
            session,
            actor,
            action="code_repository.connected",
            entity_type="code_repository",
            entity_id=repo.id,
            project_id=project_id,
            summary=f"Connected GitHub repository {info.full_name} ({repo.tracked_branch})",
            metadata={
                "full_name": info.full_name,
                "github_id": info.github_id,
                "visibility": info.visibility,
                "branch": repo.tracked_branch,
                "auth_method": credentials.method,
                "installation_id": credentials.installation_id,
                "authorised_by_user": True,
            },
        )
        ref_name, sha = client.resolve_commit(info.ref, repo.tracked_branch)
        repo.latest_commit_sha, repo.last_checked_at = sha, _now()
        snap = analysis.queue(session, actor, repo, sha, ref_name)
    return repo, snap


def _connect_credentials(
    session: Session, project_id: UUID, data: RepositoryConnect
) -> Credentials:
    if installations.active_link(session, project_id, data.installation_id) is None:
        raise ValidationFailedError(
            "That GitHub installation is not linked to this project. Connect GitHub first."
        )
    return Credentials("app", data.installation_id)


def analyse(
    session: Session,
    settings: Settings,
    actor: Actor,
    repository_id: UUID,
    provider_factory: ProviderFactory = default_provider,
) -> Snapshot:
    """Queue an analysis of the latest commit of the tracked branch. First checks that the
    repository is still reachable and is still the same repository (same GitHub id): if not, it
    is marked access_revoked. A repository marked so is checked again and restored when access
    is back. The returned analysis is queued: run it with analysis.run_in_background.

    Raises AnalysisFailed when a failure was recorded: commit, then report its error."""
    repo = _reachable(session, settings, actor, repository_id, provider_factory)
    running = analysis.in_progress(session, repo)
    if running is not None:
        raise ConflictError(
            f"{repo.full_name} is already being analysed (commit {running.commit_sha[:7]})."
        )
    done = session.scalar(
        select(Snapshot).where(
            Snapshot.repository_id == repo.id,
            Snapshot.commit_sha == repo.latest_commit_sha,
            Snapshot.status == "completed",
        )
    )
    if done is not None:
        raise ConflictError(
            f"{repo.full_name} is already analysed at commit {done.commit_sha[:7]} "
            f"({repo.tracked_branch}). Nothing has changed on that branch since."
        )
    return analysis.queue(session, actor, repo, repo.latest_commit_sha or "", repo.tracked_branch)


def check_for_updates(
    session: Session,
    settings: Settings,
    actor: Actor,
    repository_id: UUID,
    provider_factory: ProviderFactory = default_provider,
) -> Repository:
    """Look up the commit the tracked branch points to now, without analysing it. The
    repository's analysis is out of date when that commit differs from the analysed one."""
    return _reachable(session, settings, actor, repository_id, provider_factory)


def _reachable(
    session: Session,
    settings: Settings,
    actor: Actor,
    repository_id: UUID,
    provider_factory: ProviderFactory,
) -> Repository:
    repo = _visible_repository(session, actor, repository_id)
    _require_manage(session, actor, repo.project_id)
    if repo.status == "disconnected":
        raise BusinessRuleError("This repository is disconnected")
    try:
        credentials = credentials_of(repo)  # refuses connections made with the removed token
        if installations.active_link(session, repo.project_id, credentials.installation_id) is None:
            raise ProviderAccessError(
                "The GitHub installation this repository was connected through is no longer "
                "linked to the project. Connect GitHub again."
            )
    except ProviderAccessError as exc:
        _mark_access(session, actor, repo, revoked=True, reason=exc.message)
        raise AnalysisFailed(exc) from exc
    with provider_factory(settings, credentials) as client:
        ref = RepoRef(repo.owner, repo.name)
        try:
            info = client.get_repository(ref)
            if info.github_id != repo.github_id:
                raise ProviderAccessError(
                    f"{repo.full_name} on GitHub is no longer the repository that was connected "
                    "(it was deleted or replaced). Disconnect it and connect the right one."
                )
            _ref, sha = client.resolve_commit(ref, repo.tracked_branch)
        except InstallationRevokedError as exc:
            installations.mark_revoked(session, actor, repo.installation_id or 0, exc.message)
            raise AnalysisFailed(exc) from exc
        except ProviderAccessError as exc:
            _mark_access(session, actor, repo, revoked=True, reason=exc.message)
            raise AnalysisFailed(exc) from exc
    if repo.status == "access_revoked":
        _mark_access(session, actor, repo, revoked=False, reason="Access is back")
    repo.visibility = info.visibility
    repo.latest_commit_sha, repo.last_checked_at = sha, _now()
    session.flush()
    return repo


def _mark_access(
    session: Session, actor: Actor, repo: Repository, *, revoked: bool, reason: str
) -> None:
    if (repo.status == "access_revoked") == revoked:
        return
    repo.status, repo.updated_by = ("access_revoked" if revoked else "connected"), actor.id
    session.flush()
    action = "code_repository.access_revoked" if revoked else "code_repository.access_restored"
    record_event(
        session,
        actor,
        action=action,
        entity_type="code_repository",
        entity_id=repo.id,
        project_id=repo.project_id,
        summary=(
            f"The platform lost access to {repo.full_name}"
            if revoked
            else f"The platform has access to {repo.full_name} again"
        ),
        metadata={"full_name": repo.full_name, "github_id": repo.github_id, "reason": reason},
    )


def disconnect(session: Session, actor: Actor, repository_id: UUID, reason: str) -> Repository:
    """Stop using the repository. Its analysis history (metadata only) stays for traceability."""
    repo = _visible_repository(session, actor, repository_id)
    _require_manage(session, actor, repo.project_id)
    if repo.status == "disconnected":
        raise BusinessRuleError("This repository is already disconnected")
    repo.status, repo.disconnected_at, repo.updated_by = "disconnected", _now(), actor.id
    session.flush()
    record_event(
        session,
        actor,
        action="code_repository.disconnected",
        entity_type="code_repository",
        entity_id=repo.id,
        project_id=repo.project_id,
        summary=f"Disconnected GitHub repository {repo.full_name}",
        metadata={"reason": reason, "full_name": repo.full_name, "github_id": repo.github_id},
    )
    return repo


# ---------------------------------------------------------------- reading


def list_repositories(
    session: Session, actor: Actor, project_id: UUID
) -> tuple[list[Repository], dict[UUID, Snapshot], dict[UUID, Snapshot]]:
    """Repositories (connected first, newest first) with their current (newest completed) and
    latest (newest of any status) analyses."""
    projects.get_visible_project(session, actor, project_id)
    repos = list(
        session.scalars(
            select(Repository)
            .where(Repository.project_id == project_id)
            .order_by(
                (Repository.status == "disconnected"),
                Repository.created_at.desc(),
                Repository.id.desc(),
            )
        )
    )
    current: dict[UUID, Snapshot] = {}
    latest: dict[UUID, Snapshot] = {}
    if repos:
        for snap in session.scalars(
            select(Snapshot)
            .where(Snapshot.repository_id.in_([r.id for r in repos]))
            .order_by(Snapshot.created_at.desc(), Snapshot.id.desc())
        ):
            latest.setdefault(snap.repository_id, snap)
            if snap.status == "completed":
                current.setdefault(snap.repository_id, snap)
    return repos, current, latest


def list_snapshots(session: Session, actor: Actor, repository_id: UUID) -> list[Snapshot]:
    repo = _visible_repository(session, actor, repository_id)
    return list(
        session.scalars(
            select(Snapshot)
            .where(Snapshot.repository_id == repo.id)
            .order_by(Snapshot.created_at.desc(), Snapshot.id.desc())
        )
    )


def list_files(
    session: Session, actor: Actor, snapshot_id: UUID, *, q: str, offset: int, limit: int
) -> tuple[list[SnapshotFile], int]:
    snap = _visible_snapshot(session, actor, snapshot_id)
    where = [SnapshotFile.snapshot_id == snap.id]
    if q:
        where.append(SnapshotFile.path.ilike(_like(q), escape="\\"))
    total = session.scalar(select(func.count()).select_from(SnapshotFile).where(*where)) or 0
    rows = session.scalars(
        select(SnapshotFile).where(*where).order_by(SnapshotFile.path).offset(offset).limit(limit)
    ).all()
    return list(rows), int(total)


def _like(q: str) -> str:
    escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def list_symbols(
    session: Session,
    actor: Actor,
    snapshot_id: UUID,
    *,
    kind: str | None,
    q: str,
    offset: int,
    limit: int,
) -> tuple[list[Symbol], int]:
    snap = _visible_snapshot(session, actor, snapshot_id)
    where = [Symbol.snapshot_id == snap.id]
    if kind:
        where.append(Symbol.kind == kind)
    if q:
        like = _like(q)
        where.append(
            Symbol.name.ilike(like, escape="\\")
            | Symbol.path.ilike(like, escape="\\")
            | Symbol.detail.ilike(like, escape="\\")
        )
    total = session.scalar(select(func.count()).select_from(Symbol).where(*where)) or 0
    rows = session.scalars(
        select(Symbol)
        .where(*where)
        .order_by(Symbol.kind, Symbol.path, Symbol.line, Symbol.id)
        .offset(offset)
        .limit(limit)
    ).all()
    return list(rows), int(total)


def list_dependencies(
    session: Session, actor: Actor, snapshot_id: UUID, *, q: str, offset: int, limit: int
) -> tuple[list[Dependency], int]:
    snap = _visible_snapshot(session, actor, snapshot_id)
    where = [Dependency.snapshot_id == snap.id]
    if q:
        where.append(Dependency.name.ilike(_like(q), escape="\\"))
    total = session.scalar(select(func.count()).select_from(Dependency).where(*where)) or 0
    rows = session.scalars(
        select(Dependency)
        .where(*where)
        .order_by(Dependency.ecosystem, Dependency.name, Dependency.manifest_path, Dependency.id)
        .offset(offset)
        .limit(limit)
    ).all()
    return list(rows), int(total)
