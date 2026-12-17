"""Synthetic test data helpers (example.test domain only)."""

from uuid import UUID

from sqlalchemy.orm import Session

from app.modules.identity.models import ProjectMember, User
from app.shared.actor import SYSTEM_ACTOR_ID


def make_user(
    session: Session,
    email: str,
    *,
    name: str | None = None,
    roles: list[str] | None = None,
    active: bool = True,
) -> User:
    user = User(
        email=email,
        display_name=name or email.split("@")[0].title(),
        global_roles=roles or [],
        is_active=active,
        created_by=SYSTEM_ACTOR_ID,
        updated_by=SYSTEM_ACTOR_ID,
    )
    session.add(user)
    session.flush()
    return user


def add_member(session: Session, project_id: UUID, user: User, roles: list[str]) -> None:
    session.add(
        ProjectMember(
            project_id=project_id,
            user_id=user.id,
            project_roles=roles,
            created_by=SYSTEM_ACTOR_ID,
            updated_by=SYSTEM_ACTOR_ID,
        )
    )
    session.flush()


def as_user(email: str, *, mfa: bool = True) -> dict[str, str]:
    """Headers selecting a development user (APP_AUTH_MODE=local)."""
    return {"X-Dev-User": email, "X-Dev-MFA": "true" if mfa else "false"}


TEAM = {
    "pm@example.test": (["project_manager"], ["project_manager"]),
    "po@example.test": ([], ["product_owner"]),
    "ba@example.test": ([], ["business_analyst"]),
    "architect@example.test": ([], ["solution_architect"]),
    "qa@example.test": ([], ["qa_engineer"]),
    "security@example.test": ([], ["security"]),
    "compliance@example.test": (["compliance_officer"], ["compliance_officer"]),
    "ops@example.test": ([], ["operations"]),
    "dev@example.test": ([], ["developer"]),
}


def make_team(session: Session, key: str = "CBP") -> dict[str, UUID]:
    """A project with a full synthetic team plus an admin and an outsider. Returns ids."""
    from app.modules.projects.models import Project

    ids: dict[str, UUID] = {}
    users = {email: make_user(session, email, roles=g) for email, (g, _) in TEAM.items()}
    ids["admin"] = make_user(session, "admin@example.test", roles=["administrator"]).id
    ids["outsider"] = make_user(session, "outsider@example.test").id
    project = Project(
        key=key,
        name="Corporate Banking Portal",
        owner_id=users["pm@example.test"].id,
        created_by=SYSTEM_ACTOR_ID,
        updated_by=SYSTEM_ACTOR_ID,
    )
    session.add(project)
    session.flush()
    ids["project"] = project.id
    for email, (_, project_roles) in TEAM.items():
        add_member(session, project.id, users[email], project_roles)
        ids[email.split("@")[0]] = users[email].id
    return ids
