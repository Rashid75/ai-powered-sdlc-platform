"""GitHub App installations linked to projects (the recommended way to reach private code).

Flow: a project manager clicks "Connect GitHub", installs or configures the platform's GitHub App
on GitHub (choosing the account or organisation and the repositories), and GitHub sends them back
with the installation id and a one-time code. The server then proves that the person can use
that installation (github_user.verify_installation), checks that the App holds no more than read
access, and links the installation to the project. Project managers of that project can then
connect any repository the installation covers.

No credential is stored: installation tokens are minted per piece of work and kept in memory."""

from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError, BusinessRuleError, NotFoundError
from app.modules.audit.contracts import record_event
from app.modules.code_sources import github_user
from app.modules.code_sources.github import GitHubApp
from app.modules.code_sources.models import Installation, Repository
from app.modules.code_sources.provider import InstallationRevokedError, RepoInfo
from app.modules.identity import contracts as identity
from app.modules.identity.contracts import Permission
from app.modules.projects import contracts as projects
from app.shared.actor import Actor

AppFactory = Callable[[Settings], GitHubApp]
# What the platform's App may hold on an installation. Anything more is refused at link time
# (tokens are limited to contents/metadata read anyway; this keeps the App itself minimal).
ALLOWED_PERMISSIONS = {"contents": "read", "metadata": "read"}


class RecordedError(Exception):
    """A failure whose consequences were recorded (lost access, a failed analysis). The caller
    commits, then reports `error`."""

    def __init__(self, error: AppError) -> None:
        super().__init__(error.message)
        self.error = error


def default_app(settings: Settings) -> GitHubApp:
    return GitHubApp(settings)


def _now() -> datetime:
    return datetime.now(UTC)


def _require_manage(session: Session, actor: Actor, project_id: UUID) -> None:
    projects.ensure_active(session, actor, project_id)
    identity.require(session, actor, Permission.PROJECT_MANAGE, project_id)


def active_link(session: Session, project_id: UUID, installation_id: int) -> Installation | None:
    return session.scalar(
        select(Installation).where(
            Installation.project_id == project_id,
            Installation.installation_id == installation_id,
            Installation.status == "active",
        )
    )


def start(session: Session, settings: Settings, actor: Actor, project_id: UUID) -> tuple[str, str]:
    _require_manage(session, actor, project_id)
    return github_user.install_url(settings, actor.id, project_id)


def start_sign_in(
    session: Session, settings: Settings, actor: Actor, project_id: UUID
) -> tuple[str, str]:
    """Sign in to GitHub to link installations of the App that already exist."""
    _require_manage(session, actor, project_id)
    return github_user.link_url(settings, actor.id, project_id)


def link(
    session: Session,
    settings: Settings,
    actor: Actor,
    project_id: UUID,
    *,
    code: str,
    state: str,
    installation_id: int | None,
    verifier: github_user.InstallationVerifier = github_user.verify_installation,
    app_factory: AppFactory = default_app,
) -> list[Installation]:
    """Link the installation GitHub returned from installing the App or, after a plain sign-in
    (no installation id), every installation of the App the person can use on GitHub."""
    _require_manage(session, actor, project_id)
    verified = verifier(settings, actor.id, project_id, code, state, installation_id)
    ids = (installation_id,) if installation_id is not None else verified.installation_ids
    if not ids:
        raise NotFoundError(
            f"The platform's GitHub App is not installed anywhere your GitHub account "
            f"({verified.login}) can use. Install it on GitHub first.",
            # Shown to the person, who may be signed in to GitHub with the wrong account.
            details={"github_login": verified.login},
        )
    with app_factory(settings) as app:
        return [_link_one(session, actor, project_id, app, i, verified) for i in ids]


def _link_one(
    session: Session,
    actor: Actor,
    project_id: UUID,
    app: GitHubApp,
    installation_id: int,
    verified: github_user.VerifiedUser,
) -> Installation:
    info = app.installation(installation_id)
    if info.suspended:
        raise BusinessRuleError("That GitHub App installation is suspended on GitHub")
    extra = {
        k: v
        for k, v in info.permissions.items()
        if ALLOWED_PERMISSIONS.get(k) != v and v in ("write", "admin")
    }
    if extra:
        raise BusinessRuleError(
            "The platform's GitHub App has more than read access ("
            + ", ".join(f"{k}: {v}" for k, v in sorted(extra.items()))
            + "). An administrator must reduce it to Contents: read and Metadata: read."
        )
    existing = active_link(session, project_id, installation_id)
    if existing is not None:
        existing.account_login, existing.account_type = info.account_login, info.account_type
        existing.repository_selection, existing.updated_by = info.repository_selection, actor.id
        session.flush()
        return existing
    row = Installation(
        project_id=project_id,
        installation_id=info.installation_id,
        account_login=info.account_login,
        account_type=info.account_type,
        account_id=info.account_id,
        repository_selection=info.repository_selection,
        status="active",
        created_by=actor.id,
        updated_by=actor.id,
    )
    session.add(row)
    session.flush()
    record_event(
        session,
        actor,
        action="github_installation.linked",
        entity_type="github_installation",
        entity_id=row.id,
        project_id=project_id,
        summary=f"Linked the GitHub App installation for {info.account_login}",
        metadata={
            "installation_id": info.installation_id,
            "account_login": info.account_login,
            "account_type": info.account_type,
            "repository_selection": info.repository_selection,
            "permissions": info.permissions,
            "verified_github_login": verified.login,
            "verified_github_user_id": verified.github_user_id,
        },
    )
    return row


def list_links(session: Session, actor: Actor, project_id: UUID) -> list[Installation]:
    projects.get_visible_project(session, actor, project_id)
    return list(
        session.scalars(
            select(Installation)
            .where(Installation.project_id == project_id, Installation.status == "active")
            .order_by(Installation.account_login)
        )
    )


def mark_revoked(session: Session, actor: Actor, installation_id: int, reason: str) -> None:
    """The installation is gone or suspended on GitHub: every project link to it, and every
    repository reached through it, loses access."""
    for row in session.scalars(
        select(Installation).where(
            Installation.installation_id == installation_id, Installation.status == "active"
        )
    ):
        row.status, row.revoked_at, row.updated_by = "revoked", _now(), actor.id
        record_event(
            session,
            actor,
            action="github_installation.revoked",
            entity_type="github_installation",
            entity_id=row.id,
            project_id=row.project_id,
            summary=f"The GitHub App installation for {row.account_login} was removed",
            metadata={"installation_id": installation_id, "reason": reason},
        )
    _revoke_repositories(session, actor, installation_id, None, reason)
    session.flush()


def _revoke_repositories(
    session: Session, actor: Actor, installation_id: int, project_id: UUID | None, reason: str
) -> None:
    where = [
        Repository.installation_id == installation_id,
        Repository.auth_method == "app",
        Repository.status == "connected",
    ]
    if project_id is not None:
        where.append(Repository.project_id == project_id)
    for repo in session.scalars(select(Repository).where(*where)):
        repo.status, repo.updated_by = "access_revoked", actor.id
        record_event(
            session,
            actor,
            action="code_repository.access_revoked",
            entity_type="code_repository",
            entity_id=repo.id,
            project_id=repo.project_id,
            summary=f"The platform lost access to {repo.full_name}",
            metadata={"full_name": repo.full_name, "github_id": repo.github_id, "reason": reason},
        )


def repositories(
    session: Session,
    settings: Settings,
    actor: Actor,
    project_id: UUID,
    installation_id: int,
    app_factory: AppFactory = default_app,
) -> list[RepoInfo]:
    """Repositories the linked installation covers, for choosing one to connect."""
    _require_manage(session, actor, project_id)
    if active_link(session, project_id, installation_id) is None:
        raise NotFoundError("That GitHub installation is not linked to this project")
    try:
        with app_factory(settings) as app:
            return app.repositories(installation_id)
    except InstallationRevokedError as exc:
        mark_revoked(session, actor, installation_id, exc.message)
        raise RecordedError(exc) from exc


def unlink(session: Session, actor: Actor, project_id: UUID, link_id: UUID) -> Installation:
    """Stop using the installation in this project. Its repositories here lose access; their
    analysis history is kept. (Removing the App from GitHub is done on GitHub.)"""
    _require_manage(session, actor, project_id)
    row = session.get(Installation, link_id)
    if row is None or row.project_id != project_id or row.status != "active":
        raise NotFoundError("That GitHub installation is not linked to this project")
    row.status, row.unlinked_at, row.updated_by = "unlinked", _now(), actor.id
    reason = "The GitHub installation was unlinked from the project"
    _revoke_repositories(session, actor, row.installation_id, project_id, reason)
    session.flush()
    record_event(
        session,
        actor,
        action="github_installation.unlinked",
        entity_type="github_installation",
        entity_id=row.id,
        project_id=project_id,
        summary=f"Unlinked the GitHub App installation for {row.account_login}",
        metadata={"installation_id": row.installation_id},
    )
    return row
