"""The Requirement Analyst checks a requirement against the rest of its project: other
requirements, their items and accepted documentation. Findings about the existing system must cite
real passages; invented sources are dropped."""

from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.modules.agents.context import read_project_knowledge
from app.modules.agents.runner import _ground
from tests.factories import as_user, make_team

pytestmark = pytest.mark.db

BA = as_user("ba@example.test")


@pytest.fixture
def team(db_session: Session) -> dict[str, Any]:
    return make_team(db_session)


def _create(client: TestClient, team: Any, title: str, description: str) -> dict[str, Any]:
    r = client.post(
        f"/api/v1/projects/{team['project']}/requirements",
        headers=BA,
        json={"title": title, "description": description, "requirement_type": "new_feature"},
    )
    assert r.status_code == 201, r.text
    data: dict[str, Any] = r.json()
    return data


def _analyse(client: TestClient, req: Any) -> dict[str, Any]:
    r = client.post(
        f"/api/v1/requirements/{req['id']}/agent-runs",
        headers=BA,
        json={"agent_key": "requirement_analyst"},
    )
    assert r.status_code == 202, r.text
    view: dict[str, Any] = client.get(
        f"/api/v1/requirements/{req['id']}/analysis", headers=BA
    ).json()
    assert view["run"]["status"] == "succeeded", view["run"]["error"]
    return view


def test_analyst_flags_a_duplicate_and_an_open_decision_with_sources(
    db_client: TestClient, team: Any
) -> None:
    first = _create(
        db_client,
        team,
        "Corporate beneficiary management",
        "Corporate users add, edit and delete payment beneficiaries with maker-checker approval.",
    )
    second = _create(
        db_client,
        team,
        "Corporate beneficiary management for admins",
        "Corporate admins add and approve payment beneficiaries. The approval fee is to be agreed.",
    )
    view = _analyse(db_client, second)
    assert view["grounding"] == {
        "requirements_checked": 1,
        "documents_checked": 0,
        "passages": view["grounding"]["passages"],
        "new_answers": 0,
        "code_repositories": 0,
        "code_passages": 0,
    }
    assert view["grounding"]["passages"] >= 1
    duplicate = next(f for f in view["findings"] if f["kind"] == "duplicate")
    assert first["key"] in duplicate["title"]
    assert duplicate["citations"][0]["requirement_id"] == first["id"]
    assert duplicate["citations"][0]["status"] == "in_progress"
    decision = next(f for f in view["findings"] if f["kind"] == "decision")
    assert "to be agreed" in decision["text"]
    assert decision["citations"] == []
    # Both drafted a question for a person to answer; nothing is decided by the agent.
    questions = db_client.get(f"/api/v1/requirements/{second['id']}/questions", headers=BA).json()
    assert any(first["key"] in q["text"] for q in questions)
    assert all(q["status"] == "draft" for q in questions)


def test_first_requirement_has_nothing_to_check_against(db_client: TestClient, team: Any) -> None:
    only = _create(db_client, team, "Card freeze", "Customers freeze and unfreeze their card.")
    view = _analyse(db_client, only)
    assert view["grounding"]["requirements_checked"] == 0
    assert not [f for f in view["findings"] if f["citations"]]


def test_accepted_documentation_of_other_requirements_is_searched(
    db_client: TestClient, db_session: Session, team: Any
) -> None:
    first = _create(db_client, team, "Card policy", "Card rules for the corporate card programme.")
    doc = db_client.post(
        f"/api/v1/requirements/{first['id']}/documents",
        headers=BA,
        files={
            "file": (
                "card-policy.md",
                b"# Frozen cards\nA frozen corporate card must reject every new card payment.\n"
                b"# Limits\nThe daily card payment limit is SAR 20,000.\n",
                "text/markdown",
            )
        },
    ).json()
    stmts = db_client.get(f"/api/v1/documents/{doc['id']}/statements", headers=BA).json()
    frozen = next(s for s in stmts if "frozen" in s["text"].lower())
    db_client.post(
        f"/api/v1/documents/{doc['id']}/statements/accept",
        headers=BA,
        json={"statement_ids": [frozen["id"]]},
    )
    second = _create(
        db_client,
        team,
        "Payments on frozen cards",
        "Allow card payments on a frozen corporate card below SAR 500.",
    )
    knowledge = read_project_knowledge(db_session, UUID(second["id"]))
    assert knowledge["project"]["key"] == "CBP"
    assert knowledge["documents_checked"] == 1
    passage = next(p for p in knowledge["passages"] if p["kind"] == "document")
    assert passage["ref"].startswith(f"{first['key']}/card-policy.md#")
    assert passage["source"].startswith("card-policy.md")
    # Only accepted statements are used: the limit line was never accepted.
    assert not any("20,000" in p["text"] for p in knowledge["passages"])


def test_findings_citing_unknown_sources_are_dropped() -> None:
    ctx = {
        "read_project_knowledge": {
            "requirements_checked": 1,
            "documents_checked": 0,
            "passages": [
                {
                    "ref": "REQ-001/BR-01",
                    "requirement_id": "00000000-0000-0000-0000-000000000001",
                    "requirement_key": "REQ-001",
                    "requirement_title": "Card policy",
                    "status": "approved",
                    "kind": "business_rule",
                    "text": "Frozen cards reject payments.",
                    "relevance": 3,
                }
            ],
        },
        "read_confirmed_answers": [{"question_key": "Q-01", "question": "q", "answer": "a"}],
    }
    base = {"title": None, "severity": "high", "section": None}
    out = _ground(
        ctx,
        {
            "summary": "s",
            "findings": [
                {**base, "kind": "conflict", "text": "real", "citations": ["REQ-001/BR-01"]},
                {**base, "kind": "conflict", "text": "invented", "citations": ["REQ-999"]},
                {**base, "kind": "gap", "text": "gap", "citations": ["REQ-001/BR-01"]},
            ],
            "questions": [
                {"text": "a", "finding_index": 1},
                {"text": "b", "finding_index": 2},
                {"text": "c", "finding_index": None},
            ],
        },
    )
    assert [f["text"] for f in out["findings"]] == ["real", "gap"]
    assert out["findings"][0]["citations"][0]["requirement_key"] == "REQ-001"
    assert out["findings"][0]["citations"][0]["status"] == "approved"
    assert out["findings"][1]["citations"] == []
    assert [(q["text"], q["finding_index"]) for q in out["questions"]] == [("b", 1), ("c", None)]
    assert out["grounding"]["dropped_uncited"] == 1
    assert out["grounding"]["answers_used"] == ["Q-01"]


def test_new_confirmed_answers_are_offered_for_reanalysis(db_client: TestClient, team: Any) -> None:
    req = _create(db_client, team, "Card freeze", "Customers freeze and unfreeze their card.")
    assert _analyse(db_client, req)["grounding"]["new_answers"] == 0
    base = f"/api/v1/requirements/{req['id']}/questions"
    q = db_client.post(
        base, headers=BA, json={"text": "What does unfreezing cost?", "owner_id": str(team["po"])}
    ).json()
    db_client.post(f"{base}/send", headers=BA, json={"question_ids": [q["id"]]})
    po = as_user("po@example.test")
    db_client.post(f"{base}/{q['id']}/answers", headers=po, json={"body": "The fee is TBD."})
    db_client.post(f"{base}/{q['id']}/send-for-review", headers=po)
    db_client.post(f"{base}/{q['id']}/final-answer/draft", headers=BA)
    ok = db_client.post(f"{base}/{q['id']}/confirm-question", headers=BA, json={})
    assert ok.json()["status"] == "confirmed", ok.text

    view = db_client.get(f"/api/v1/requirements/{req['id']}/analysis", headers=BA).json()
    assert view["grounding"]["new_answers"] == 1
    # Re-running reads the confirmed answer: the open fee becomes a decision to make.
    rerun = _analyse(db_client, req)
    assert rerun["grounding"]["new_answers"] == 0
    decision = next(f for f in rerun["findings"] if f["kind"] == "decision")
    assert q["key"] in decision["title"]
