"""Context tools: the ONLY data an agent can read. Each tool is read-only, scoped to one
requirement, and must be declared by the agent definition. There are no write tools: agent output
is applied by the runner through module contracts, as suggestions."""

from collections.abc import Callable
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.modules.code_sources import contracts as code_sources
from app.modules.documents import contracts as documents
from app.modules.policies import contracts as policies
from app.modules.projects import contracts as projects
from app.modules.requirements import contracts as requirements
from app.modules.stakeholders import contracts as stakeholders

Tool = Callable[[Session, UUID], Any]


def read_requirement(session: Session, rid: UUID) -> dict[str, Any]:
    r = requirements.load_requirement(session, rid)
    return {
        "key": r.key,
        "title": r.title,
        "description": r.description,
        "business_objective": r.business_objective,
        "requirement_type": r.requirement_type,
        "priority": r.priority,
        "stage": r.stage,
    }


def read_template(session: Session, rid: UUID) -> dict[str, Any]:
    r = requirements.load_requirement(session, rid)
    t = policies.get_template(session, r.template_id)
    return t.model_dump(mode="json")


def read_items(session: Session, rid: UUID) -> list[dict[str, Any]]:
    items = requirements.list_items(session, rid)
    keys = {i.id: i.key for i in items}
    return [
        {
            "key": i.key,
            "type": i.item_type,
            "title": i.title,
            "body": i.body,
            "section": i.section,
            "state": i.confirmation_state,
            "id": str(i.id),
            "parent_id": str(i.parent_id) if i.parent_id else None,
            # Readable traceability: the story an item belongs to, and how many answers,
            # decisions or documents it cites.
            "parent_key": keys.get(i.parent_id) if i.parent_id else None,
            "source_count": i.source_count,
        }
        for i in items
    ]


def read_findings(session: Session, rid: UUID) -> list[dict[str, Any]]:
    return [f.model_dump(mode="json") for f in requirements.list_findings(session, rid)]


def read_questions(session: Session, rid: UUID) -> list[dict[str, Any]]:
    return [q.model_dump(mode="json") for q in stakeholders.questions_with_answers(session, rid)]


def read_confirmed_answers(session: Session, rid: UUID) -> list[dict[str, str]]:
    return stakeholders.confirmed_answers(session, rid)


def read_answer_warnings(session: Session, rid: UUID) -> list[dict[str, Any]]:
    return stakeholders.answer_warnings(session, rid)


def read_decisions(session: Session, rid: UUID) -> list[dict[str, str]]:
    return stakeholders.decisions_text(session, rid)


def read_trace_links(session: Session, rid: UUID) -> list[dict[str, Any]]:
    return [
        {k: str(v) if isinstance(v, UUID) else v for k, v in link.items()}
        for link in requirements.trace_links(session, rid)
    ]


def read_project_knowledge(session: Session, rid: UUID) -> dict[str, Any]:
    """The project this requirement belongs to, and the passages of its OTHER requirements and their
    accepted document statements most relevant to this one (never other projects, never the whole
    project). Each passage has a `ref`
    that findings about the existing system must cite."""
    r = requirements.load_requirement(session, rid)
    project = projects.get_project(session, r.project_id)
    knowledge = requirements.project_knowledge(
        session, rid, documents=documents.accepted_statements(session, r.project_id)
    )
    return {
        "project": {
            "key": project.key if project else None,
            "name": project.name if project else None,
            "description": project.description if project else None,
        },
        **knowledge,
    }


def read_code_index(session: Session, rid: UUID) -> dict[str, Any]:
    """The parts of the project's code index most relevant to this requirement: names of routes,
    entities, business-rule constants, classes and functions, each with repository, file, line and
    commit. References only, never code, and only from this requirement's own project."""
    r = requirements.load_requirement(session, rid)
    text = " ".join(
        [r.title, r.description, r.business_objective or ""]
        + [f"{i['title']} {i['body']}" for i in read_items(session, rid)]
    )
    return code_sources.code_knowledge(session, r.project_id, text)


def read_project_classification(session: Session, rid: UUID) -> str:
    r = requirements.load_requirement(session, rid)
    project = projects.get_project(session, r.project_id)
    # Fail safe: unknown classification is treated as the most sensitive.
    return project.data_classification if project else "restricted"


TOOLS: dict[str, Tool] = {
    "read_requirement": read_requirement,
    "read_template": read_template,
    "read_items": read_items,
    "read_findings": read_findings,
    "read_questions": read_questions,
    "read_confirmed_answers": read_confirmed_answers,
    "read_answer_warnings": read_answer_warnings,
    "read_decisions": read_decisions,
    "read_trace_links": read_trace_links,
    "read_project_knowledge": read_project_knowledge,
    "read_code_index": read_code_index,
}


def gather(session: Session, rid: UUID, tools: tuple[str, ...]) -> dict[str, Any]:
    unknown = set(tools) - set(TOOLS)
    if unknown:  # pragma: no cover - registry is code
        raise ValueError(f"Undeclared context tools: {unknown}")
    return {name: TOOLS[name](session, rid) for name in tools}
