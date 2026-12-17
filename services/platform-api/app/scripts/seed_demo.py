"""Load SYNTHETIC demo data for local development.

    uv run python -m app.scripts.seed_demo

Refuses to run unless APP_ENV=local. All people use the reserved ``example.test`` domain and
fictional names; no real customer, employee or production data is ever loaded. Safe to re-run
(existing users/projects are left as they are).
"""

import sys

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.modules.audit.contracts import record_event
from app.modules.identity.models import ProjectMember, User
from app.modules.identity.repository import get_membership, get_user_by_email
from app.modules.projects.models import Project
from app.modules.projects.repository import get_by_key
from app.shared.actor import SYSTEM_ACTOR, SYSTEM_ACTOR_ID
from app.shared.db.session import create_db_engine, make_session_factory

# email, name, job title, global roles, demo-project roles
DEMO_USERS: list[tuple[str, str, str, list[str], list[str]]] = [
    ("admin@example.test", "Alex Admin", "Platform administrator", ["administrator"], []),
    # A second administrator, so four-eyes approval of AI settings can be exercised locally.
    (
        "admin2@example.test",
        "Noor Admin",
        "Platform administrator (second approver)",
        ["administrator"],
        [],
    ),
    (
        "pm@example.test",
        "Priya Manager",
        "Project manager",
        ["project_manager"],
        ["project_manager"],
    ),
    (
        "po@example.test",
        "Omar Owner",
        "Product owner",
        ["product_owner"],
        ["product_owner", "approver"],
    ),
    ("ba@example.test", "Bilal Analyst", "Business analyst", [], ["business_analyst"]),
    ("architect@example.test", "Sara Architect", "Solution architect", [], ["solution_architect"]),
    ("techlead@example.test", "Tariq Lead", "Tech lead", [], ["tech_lead"]),
    ("qa@example.test", "Quinn Tester", "QA engineer", [], ["qa_engineer"]),
    ("security@example.test", "Sam Secure", "Security engineer", [], ["security"]),
    (
        "compliance@example.test",
        "Carla Compliance",
        "Compliance officer",
        ["compliance_officer"],
        ["compliance_officer"],
    ),
    (
        "ops@example.test",
        "Olivia Ops",
        "Banking operations lead",
        [],
        ["operations", "stakeholder"],
    ),
    ("ux@example.test", "Uma Designer", "UX designer", [], ["ux_designer"]),
    ("dev@example.test", "Dana Developer", "Developer", [], ["developer"]),
]

DEMO_PROJECT = (
    "CBP",
    "Corporate Banking Portal (demo)",
    "Synthetic demo project for exploring the Requirement Phase workflow.",
)


def seed(session: Session) -> list[str]:
    created: list[str] = []
    users: dict[str, User] = {}
    for email, name, title, roles, _ in DEMO_USERS:
        user = get_user_by_email(session, email)
        if user is None:
            user = User(
                email=email,
                display_name=name,
                job_title=title,
                global_roles=roles,
                created_by=SYSTEM_ACTOR_ID,
                updated_by=SYSTEM_ACTOR_ID,
            )
            session.add(user)
            session.flush()
            record_event(
                session,
                SYSTEM_ACTOR,
                action="user.created",
                entity_type="user",
                entity_id=user.id,
                summary=f"Seeded demo user {name}",
            )
            created.append(f"user {email}")
        users[email] = user

    key, name, description = DEMO_PROJECT
    project = get_by_key(session, key)
    if project is None:
        project = Project(
            key=key,
            name=name,
            description=description,
            owner_id=users["po@example.test"].id,
            created_by=SYSTEM_ACTOR_ID,
            updated_by=SYSTEM_ACTOR_ID,
        )
        session.add(project)
        session.flush()
        record_event(
            session,
            SYSTEM_ACTOR,
            action="project.created",
            entity_type="project",
            entity_id=project.id,
            project_id=project.id,
            summary=f"Seeded demo project {key}",
        )
        created.append(f"project {key}")

    for email, _, _, _, project_roles in DEMO_USERS:
        if project_roles and get_membership(session, project.id, users[email].id) is None:
            session.add(
                ProjectMember(
                    project_id=project.id,
                    user_id=users[email].id,
                    project_roles=project_roles,
                    created_by=SYSTEM_ACTOR_ID,
                    updated_by=SYSTEM_ACTOR_ID,
                )
            )
            created.append(f"member {email}")
    session.flush()
    return created


def main() -> None:
    settings = Settings()
    if settings.env != "local":
        sys.exit("Refusing to load demo data: APP_ENV is not 'local'.")
    engine = create_db_engine(settings)
    factory = make_session_factory(engine)
    with factory() as session, session.begin():
        created = seed(session)
    engine.dispose()
    print("Demo data loaded:" if created else "Demo data already present.")
    for line in created:
        print(f"  + {line}")


if __name__ == "__main__":
    main()
