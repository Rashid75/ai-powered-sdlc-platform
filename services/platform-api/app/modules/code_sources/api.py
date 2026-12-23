from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Header, Query, Request, status
from starlette.concurrency import run_in_threadpool

from app.core.config import Settings, get_settings
from app.core.errors import ValidationFailedError
from app.modules.code_sources import analysis, github, github_user, installations, service, webhooks
from app.modules.code_sources.installations import RecordedError
from app.modules.code_sources.models import Repository, Snapshot
from app.modules.code_sources.schemas import (
    DependencyOut,
    DependencyPage,
    GitHubAuthorize,
    GitHubStatus,
    InstallationLink,
    InstallationOut,
    InstallationRepository,
    RepositoryConnect,
    RepositoryDisconnect,
    RepositoryOut,
    SnapshotFileOut,
    SnapshotFilePage,
    SnapshotOut,
    SymbolOut,
    SymbolPage,
    WebhookResult,
)
from app.modules.identity import contracts as identity
from app.modules.identity.contracts import CurrentActor, Permission
from app.modules.projects import contracts as projects
from app.shared import secrets
from app.shared.db.session import DbSession

router = APIRouter(tags=["code repositories"])


def _names(session: DbSession, ids: set[UUID]) -> dict[UUID, str]:
    return {k: u.display_name for k, u in identity.get_users(session, list(ids)).items()}


def _snapshot_out(snap: Snapshot, names: dict[UUID, str]) -> SnapshotOut:
    out = SnapshotOut.model_validate(snap)
    out.created_by_name = names.get(snap.created_by)
    return out


def _repository_out(
    session: DbSession,
    repos: list[Repository],
    current: dict[UUID, Snapshot],
    latest: dict[UUID, Snapshot],
) -> list[RepositoryOut]:
    snaps = [*current.values(), *latest.values()]
    names = _names(session, {r.created_by for r in repos} | {s.created_by for s in snaps})
    out = []
    for r in repos:
        o = RepositoryOut.model_validate(r)
        o.created_by_name = names.get(r.created_by)
        if r.id in current:
            o.current_snapshot = _snapshot_out(current[r.id], names)
            o.stale = r.status != "disconnected" and bool(
                r.latest_commit_sha and r.latest_commit_sha != current[r.id].commit_sha
            )
        if r.id in latest:
            o.latest_snapshot = _snapshot_out(latest[r.id], names)
        out.append(o)
    return out


def _one(session: DbSession, actor: CurrentActor, repo: Repository) -> RepositoryOut:
    repos, current, latest = service.list_repositories(session, actor, repo.project_id)
    return next(o for o in _repository_out(session, repos, current, latest) if o.id == repo.id)


def _provider_factory(request: Request) -> service.ProviderFactory:
    """Tests replace GitHub through app.state; production uses the real provider."""
    factory: service.ProviderFactory | None = getattr(
        request.app.state, "github_client_factory", None
    )
    return factory or service.default_provider


def _installation_verifier(request: Request) -> github_user.InstallationVerifier:
    verifier: github_user.InstallationVerifier | None = getattr(
        request.app.state, "github_installation_verifier", None
    )
    return verifier or github_user.verify_installation


def _app_factory(request: Request) -> installations.AppFactory:
    factory: installations.AppFactory | None = getattr(
        request.app.state, "github_app_factory", None
    )
    return factory or installations.default_app


Factory = Annotated[service.ProviderFactory, Depends(_provider_factory)]
InstallVerifier = Annotated[github_user.InstallationVerifier, Depends(_installation_verifier)]
AppFactory = Annotated[installations.AppFactory, Depends(_app_factory)]
AppSettings = Annotated[Settings, Depends(get_settings)]


@router.get("/projects/{project_id}/repositories")
def list_repositories(
    project_id: UUID, actor: CurrentActor, session: DbSession
) -> list[RepositoryOut]:
    repos, current, latest = service.list_repositories(session, actor, project_id)
    return _repository_out(session, repos, current, latest)


@router.get("/projects/{project_id}/repositories/github")
def github_status(
    project_id: UUID, actor: CurrentActor, session: DbSession, settings: AppSettings
) -> GitHubStatus:
    """What the deployment allows for GitHub, for the connect dialog. No secret values."""
    projects.get_visible_project(session, actor, project_id)
    identity.require(session, actor, Permission.PROJECT_MANAGE, project_id)
    return GitHubStatus(
        api_host=secrets.host_of(settings.github_api_url) or "",
        web_host=settings.github_web_host,
        app_configured=(
            github.app_configured(settings)
            and bool(settings.github_app_slug)
            and github_user.available(settings)
        ),
    )


def _run(
    request: Request,
    background: BackgroundTasks,
    session: DbSession,
    settings: Settings,
    actor: CurrentActor,
    snap: Snapshot,
    factory: service.ProviderFactory,
) -> None:
    """Commit the queued analysis now (the job may start before the request's own commit), then
    run it after the response is sent, in its own transaction."""
    session.commit()
    background.add_task(
        analysis.run_in_background,
        request.app.state.session_factory,
        settings,
        actor,
        snap.id,
        factory,
    )


@router.post("/projects/{project_id}/repositories", status_code=status.HTTP_201_CREATED)
def connect_repository(
    project_id: UUID,
    data: RepositoryConnect,
    request: Request,
    background: BackgroundTasks,
    actor: CurrentActor,
    session: DbSession,
    settings: AppSettings,
    factory: Factory,
) -> RepositoryOut:
    """Connect and queue the first analysis; it runs in the background (poll the repository)."""
    repo, snap = service.connect(session, settings, actor, project_id, data, factory)
    out = _one(session, actor, repo)
    _run(request, background, session, settings, actor, snap, factory)
    return out


@router.post("/repositories/{repository_id}/analyse", status_code=status.HTTP_202_ACCEPTED)
def analyse_repository(
    repository_id: UUID,
    request: Request,
    background: BackgroundTasks,
    actor: CurrentActor,
    session: DbSession,
    settings: AppSettings,
    factory: Factory,
) -> SnapshotOut:
    """Queue an analysis of the branch's latest commit; it runs in the background."""
    try:
        snap = service.analyse(session, settings, actor, repository_id, factory)
    except RecordedError as failed:
        # Keep the record of the failure (lost access), then report it.
        session.commit()
        raise failed.error from None
    out = _snapshot_out(snap, _names(session, {snap.created_by}))
    _run(request, background, session, settings, actor, snap, factory)
    return out


@router.post("/repositories/{repository_id}/check")
def check_repository(
    repository_id: UUID,
    actor: CurrentActor,
    session: DbSession,
    settings: AppSettings,
    factory: Factory,
) -> RepositoryOut:
    """Look up the branch's latest commit on GitHub; `stale` says whether to analyse again."""
    try:
        repo = service.check_for_updates(session, settings, actor, repository_id, factory)
    except RecordedError as failed:
        session.commit()
        raise failed.error from None
    return _one(session, actor, repo)


@router.post("/repositories/{repository_id}/disconnect")
def disconnect_repository(
    repository_id: UUID, data: RepositoryDisconnect, actor: CurrentActor, session: DbSession
) -> RepositoryOut:
    repo = service.disconnect(session, actor, repository_id, data.reason)
    return _one(session, actor, repo)


@router.get("/repositories/{repository_id}/snapshots")
def list_snapshots(
    repository_id: UUID, actor: CurrentActor, session: DbSession
) -> list[SnapshotOut]:
    snaps = service.list_snapshots(session, actor, repository_id)
    names = _names(session, {s.created_by for s in snaps})
    return [_snapshot_out(s, names) for s in snaps]


@router.get("/snapshots/{snapshot_id}/files")
def list_files(
    snapshot_id: UUID,
    actor: CurrentActor,
    session: DbSession,
    q: Annotated[str, Query(max_length=200)] = "",
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> SnapshotFilePage:
    rows, total = service.list_files(
        session, actor, snapshot_id, q=q.strip(), offset=offset, limit=limit
    )
    return SnapshotFilePage(items=[SnapshotFileOut.model_validate(r) for r in rows], total=total)


@router.get("/snapshots/{snapshot_id}/symbols")
def list_symbols(
    snapshot_id: UUID,
    actor: CurrentActor,
    session: DbSession,
    kind: Annotated[str | None, Query(pattern="^(class|function|route|entity|rule)$")] = None,
    q: Annotated[str, Query(max_length=200)] = "",
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> SymbolPage:
    """The code index of an analysis: names with file and line, never code."""
    rows, total = service.list_symbols(
        session, actor, snapshot_id, kind=kind, q=q.strip(), offset=offset, limit=limit
    )
    return SymbolPage(items=[SymbolOut.model_validate(r) for r in rows], total=total)


@router.get("/snapshots/{snapshot_id}/dependencies")
def list_dependencies(
    snapshot_id: UUID,
    actor: CurrentActor,
    session: DbSession,
    q: Annotated[str, Query(max_length=200)] = "",
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> DependencyPage:
    rows, total = service.list_dependencies(
        session, actor, snapshot_id, q=q.strip(), offset=offset, limit=limit
    )
    return DependencyPage(items=[DependencyOut.model_validate(r) for r in rows], total=total)


# ---------------------------------------------------------------- GitHub webhooks


@router.post("/github/webhooks")
async def github_webhook(
    request: Request,
    session: DbSession,
    x_github_event: Annotated[str, Header(max_length=40)],
    x_github_delivery: Annotated[str, Header(max_length=64)],
    x_hub_signature_256: Annotated[str | None, Header(max_length=100)] = None,
) -> WebhookResult:
    """Called by GitHub, not by people: authenticated by the delivery's HMAC signature."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > webhooks.MAX_BODY_BYTES:
        raise ValidationFailedError("The webhook payload is too large")
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > webhooks.MAX_BODY_BYTES:
            raise ValidationFailedError("The webhook payload is too large")
    # Database work runs in the thread pool, like every other (synchronous) endpoint.
    handled, detail = await run_in_threadpool(
        webhooks.receive,
        session,
        bytes(body),
        x_github_event,
        x_github_delivery,
        x_hub_signature_256,
    )
    return WebhookResult(event=x_github_event, handled=handled, detail=detail)


# ---------------------------------------------------------------- GitHub App installations


@router.post("/projects/{project_id}/github/installations/start")
def start_installation(
    project_id: UUID, actor: CurrentActor, session: DbSession, settings: AppSettings
) -> GitHubAuthorize:
    """Where to send the person to install the App and choose an account and repositories."""
    url, state = installations.start(session, settings, actor, project_id)
    return GitHubAuthorize(url=url, state=state)


@router.post("/projects/{project_id}/github/installations/sign-in")
def sign_in_to_link(
    project_id: UUID, actor: CurrentActor, session: DbSession, settings: AppSettings
) -> GitHubAuthorize:
    """Where to send the person to sign in to GitHub, to link installations of the App that
    already exist (nothing changes on GitHub)."""
    url, state = installations.start_sign_in(session, settings, actor, project_id)
    return GitHubAuthorize(url=url, state=state)


@router.post("/projects/{project_id}/github/installations", status_code=status.HTTP_201_CREATED)
def link_installation(
    project_id: UUID,
    data: InstallationLink,
    actor: CurrentActor,
    session: DbSession,
    settings: AppSettings,
    verifier: InstallVerifier,
    app_factory: AppFactory,
) -> list[InstallationOut]:
    """Links the installation from the install callback, or every installation of the App the
    person can use after a plain sign-in. 404 when there is none: install the App first."""
    rows = installations.link(
        session,
        settings,
        actor,
        project_id,
        code=data.code,
        state=data.state,
        installation_id=data.installation_id,
        verifier=verifier,
        app_factory=app_factory,
    )
    return [InstallationOut.model_validate(r) for r in rows]


@router.get("/projects/{project_id}/github/installations")
def list_installations(
    project_id: UUID, actor: CurrentActor, session: DbSession
) -> list[InstallationOut]:
    return [
        InstallationOut.model_validate(r)
        for r in installations.list_links(session, actor, project_id)
    ]


@router.get("/projects/{project_id}/github/installations/{installation_id}/repositories")
def installation_repositories(
    project_id: UUID,
    installation_id: int,
    actor: CurrentActor,
    session: DbSession,
    settings: AppSettings,
    app_factory: AppFactory,
) -> list[InstallationRepository]:
    try:
        repos = installations.repositories(
            session, settings, actor, project_id, installation_id, app_factory
        )
    except RecordedError as failed:
        session.commit()
        raise failed.error from None
    return [
        InstallationRepository(
            github_id=r.github_id,
            full_name=r.full_name,
            visibility=r.visibility,
            default_branch=r.default_branch,
        )
        for r in repos
    ]


@router.post("/projects/{project_id}/github/installations/{link_id}/unlink")
def unlink_installation(
    project_id: UUID, link_id: UUID, actor: CurrentActor, session: DbSession
) -> InstallationOut:
    return InstallationOut.model_validate(installations.unlink(session, actor, project_id, link_id))
