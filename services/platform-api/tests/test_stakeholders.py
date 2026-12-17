from datetime import date, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.modules.policies.contracts import PHASE_ROLES
from app.modules.policies.models import Template
from app.modules.stakeholders import contracts as stakeholders
from app.modules.stakeholders.models import Assignment, Question
from tests.db_support import test_settings as make_settings
from tests.factories import as_user, make_team

pytestmark = pytest.mark.db

BA = as_user("ba@example.test")


@pytest.fixture
def team(db_session: Session) -> dict[str, Any]:
    return make_team(db_session)


@pytest.fixture
def req(db_client: TestClient, team: Any) -> dict[str, Any]:
    r = db_client.post(
        f"/api/v1/projects/{team['project']}/requirements",
        headers=BA,
        json={
            "title": "Bulk payroll upload",
            "description": "Upload and approve payroll files.",
            "requirement_type": "payment_workflow",
        },
    )
    assert r.status_code == 201, r.text
    data: dict[str, Any] = r.json()
    return data


def _unread(client: TestClient, email: str) -> list[dict[str, Any]]:
    page = client.get("/api/v1/me/notifications?unread_only=true", headers=as_user(email)).json()
    items: list[dict[str, Any]] = page["items"]
    return items


def test_template_suggestions_and_apply(db_client: TestClient, team: Any, req: Any) -> None:
    base = f"/api/v1/requirements/{req['id']}/stakeholders"
    suggestions = db_client.get(f"{base}/suggestions", headers=BA).json()
    roles = {s["role"] for s in suggestions}
    assert {"product_owner", "business_analyst", "compliance_officer", "security"} <= roles
    # Only business requirement phase roles are suggested (migration 0017).
    assert roles <= {
        "product_owner",
        "business_analyst",
        "compliance_officer",
        "security",
        "solution_architect",
        "qa_engineer",
    }
    dev = as_user("dev@example.test")
    assert db_client.post(f"{base}/suggestions/apply", headers=dev).status_code == 403
    applied = db_client.post(f"{base}/suggestions/apply", headers=BA).json()
    assert len(applied) == len(suggestions)
    overview = db_client.get(base, headers=BA).json()
    assert len(overview["assignments"]) == len(suggestions)
    titles = [n["title"] for n in _unread(db_client, "security@example.test")]
    assert any("REQ-001" in t and "security" in t for t in titles)


def test_assign_requires_project_member(db_client: TestClient, team: Any, req: Any) -> None:
    r = db_client.post(
        f"/api/v1/requirements/{req['id']}/stakeholders",
        headers=BA,
        json={"user_id": str(team["outsider"]), "role": "reviewer"},
    )
    assert r.status_code == 422


def test_question_lifecycle(db_client: TestClient, team: Any, req: Any) -> None:
    base = f"/api/v1/requirements/{req['id']}/questions"
    drafted = db_client.post(f"{base}/from-template", headers=BA).json()
    assert len(drafted) >= 5
    assert all(q["status"] == "draft" for q in drafted)
    threshold = next(q for q in drafted if "second approver" in q["text"])
    assert threshold["owner_name"] == "Po"
    assert threshold["is_mandatory"] is True
    # Importing again does not duplicate.
    assert db_client.post(f"{base}/from-template", headers=BA).json() == []

    sent = db_client.post(f"{base}/send", headers=BA, json={"question_ids": [threshold["id"]]})
    assert sent.json()[0]["status"] == "open"
    assert any(threshold["key"] in n["title"] for n in _unread(db_client, "po@example.test"))

    po = as_user("po@example.test")
    ans = db_client.post(
        f"{base}/{threshold['id']}/answers", headers=po, json={"body": "Above SAR 50,000"}
    )
    assert ans.status_code == 201, ans.text
    ok = db_client.post(
        f"{base}/{threshold['id']}/confirm", headers=BA, json={"answer_id": ans.json()["id"]}
    )
    assert ok.json()["status"] == "confirmed"
    assert ok.json()["answers"][0]["is_accepted"] is True
    gate = db_client.get(f"/api/v1/requirements/{req['id']}", headers=BA).json()
    assert gate["open_questions"] == len(drafted) - 1


def test_question_without_owner_cannot_be_sent(db_client: TestClient, team: Any, req: Any) -> None:
    base = f"/api/v1/requirements/{req['id']}/questions"
    q = db_client.post(base, headers=BA, json={"text": "Which currencies?"}).json()
    r = db_client.post(f"{base}/send", headers=BA, json={"question_ids": [q["id"]]})
    assert r.status_code == 422


def test_conflict_resolved_by_decision(db_client: TestClient, team: Any, req: Any) -> None:
    base = f"/api/v1/requirements/{req['id']}"
    conflict = db_client.post(
        f"{base}/conflicts",
        headers=BA,
        json={
            "title": "Approval threshold",
            "description": "PO and Compliance disagree on the threshold.",
            "positions": [
                {"user_id": str(team["po"]), "position": "SAR 50,000"},
                {"user_id": str(team["compliance"]), "position": "SAR 10,000"},
            ],
        },
    ).json()
    assert stakeholders.gate_counts.__name__  # contract exists
    dev = as_user("dev@example.test")
    body = {
        "title": "Threshold is SAR 10,000",
        "decision": "Use the lower threshold for the first release.",
        "conflict_id": conflict["id"],
    }
    assert db_client.post(f"{base}/decisions", headers=dev, json=body).status_code == 403
    d = db_client.post(f"{base}/decisions", headers=as_user("po@example.test"), json=body)
    assert d.status_code == 201, d.text
    assert d.json()["key"] == "D-01"
    conflicts = db_client.get(f"{base}/conflicts", headers=BA).json()
    assert conflicts[0]["status"] == "resolved"
    assert any("D-01" in n["title"] for n in _unread(db_client, "compliance@example.test"))


def test_comments_with_mentions(db_client: TestClient, team: Any, req: Any) -> None:
    base = f"/api/v1/requirements/{req['id']}/comments"
    r = db_client.post(
        base, headers=BA, json={"body": "Please check limits", "mentions": [str(team["ops"])]}
    )
    assert r.status_code == 201, r.text
    assert any("mentioned you" in n["title"] for n in _unread(db_client, "ops@example.test"))
    bad = db_client.post(base, headers=BA, json={"body": "Hi", "mentions": [str(team["outsider"])]})
    assert bad.status_code == 422
    other = as_user("qa@example.test")
    assert (
        db_client.patch(f"{base}/{r.json()['id']}", headers=other, json={"body": "x"}).status_code
        == 409
    )
    assert db_client.delete(f"{base}/{r.json()['id']}", headers=BA).status_code == 204
    assert db_client.get(base, headers=BA).json()[0]["body"] == "[deleted]"


def test_reminders_then_escalation(
    db_client: TestClient, team: Any, req: Any, db_session: Session
) -> None:
    base = f"/api/v1/requirements/{req['id']}/questions"
    q = db_client.post(
        base, headers=BA, json={"text": "Daily limit?", "owner_id": str(team["po"])}
    ).json()
    db_client.post(f"{base}/send", headers=BA, json={"question_ids": [q["id"]]})
    row = db_session.get(Question, q["id"])
    assert row is not None
    row.due_date = date.today() - timedelta(days=3)
    db_session.flush()
    settings = make_settings(reminder_interval_hours=0, escalate_after_reminders=2)
    assert stakeholders.run_reminders(db_session, settings) == {"reminded": 1, "escalated": 0}
    assert stakeholders.run_reminders(db_session, settings) == {"reminded": 1, "escalated": 1}
    assert stakeholders.run_reminders(db_session, settings) == {"reminded": 1, "escalated": 0}
    titles = [n["title"] for n in _unread(db_client, "pm@example.test")]
    assert any("Escalation" in t for t in titles)


def test_notifications_read_and_dispatch(db_client: TestClient, team: Any, req: Any) -> None:
    db_client.post(f"/api/v1/requirements/{req['id']}/stakeholders/suggestions/apply", headers=BA)
    po = as_user("po@example.test")
    page = db_client.get("/api/v1/me/notifications", headers=po).json()
    assert page["unread"] >= 1
    db_client.post("/api/v1/me/notifications/read-all", headers=po)
    assert db_client.get("/api/v1/me/notifications", headers=po).json()["unread"] == 0
    admin = as_user("admin@example.test")
    assert db_client.post("/api/v1/admin/notifications/dispatch", headers=BA).status_code == 403
    result = db_client.post("/api/v1/admin/notifications/dispatch", headers=admin).json()
    assert result["sent"] >= 1


def test_stakeholder_screen_and_send_questions(db_client: TestClient, team: Any, req: Any) -> None:
    base = f"/api/v1/requirements/{req['id']}"
    db_client.post(f"{base}/agent-runs", headers=BA, json={"agent_key": "requirement_analyst"})
    db_client.post(f"{base}/stakeholders/suggestions/apply", headers=BA)
    view = db_client.get(f"{base}/stakeholders", headers=BA).json()
    resp = {a["role"]: a["responsibility"] for a in view["assignments"]}
    assert resp["product_owner"] == "approve"
    assert resp["business_analyst"] == "input"
    assert view["draft_questions"] > 0
    assert sum(a["question_count"] for a in view["assignments"]) >= view["draft_questions"]
    dev = as_user("dev@example.test")
    assert (
        db_client.post(f"{base}/stakeholders/send-questions", headers=dev, json={}).status_code
        == 403
    )
    r = db_client.post(f"{base}/stakeholders/send-questions", headers=BA, json={})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["sent"] == view["draft_questions"]
    assert out["unassigned"] == []
    qs = db_client.get(f"{base}/questions", headers=BA).json()
    assert all(q["status"] != "draft" and q["owner_id"] for q in qs)

    # In-app reminders and escalation (email and Teams come later).
    assert db_client.post(f"{base}/questions/remind", headers=dev, json={}).status_code == 403
    rem = db_client.post(f"{base}/questions/remind", headers=BA, json={}).json()
    assert rem["notified"] == out["sent"]
    esc = db_client.post(f"{base}/questions/remind", headers=BA, json={"escalate": True}).json()
    assert esc["notified"] == out["sent"]


def test_only_phase_roles_can_be_assigned(db_client: TestClient, team: Any, req: Any) -> None:
    base = f"/api/v1/requirements/{req['id']}/stakeholders"
    r = db_client.post(base, headers=BA, json={"user_id": str(team["dev"]), "role": "devops"})
    assert r.status_code == 422
    assert "business requirement phase" in r.text


def test_old_template_version_asks_only_for_phase_roles(
    db_client: TestClient, team: Any, req: Any, db_session: Session
) -> None:
    """A requirement pinned to a template version from before migration 0017 may list roles
    that are no longer part of this phase. They are not suggested and do not block the gate."""
    template = db_session.get(Template, req["template_id"])
    assert template is not None
    template.mandatory_stakeholder_roles = [*template.mandatory_stakeholder_roles, "operations"]
    template.approval_roles = [*template.approval_roles, "ux_designer"]
    db_session.flush()
    base = f"/api/v1/requirements/{req['id']}"
    suggested = db_client.get(f"{base}/stakeholders/suggestions", headers=BA).json()
    assert {s["role"] for s in suggested} <= set(PHASE_ROLES)
    overview = db_client.get(f"{base}/stakeholders", headers=BA).json()
    assert "operations" not in overview["mandatory_roles"]
    assert "ux_designer" not in overview["approval_roles"]
    gate = db_client.get(f"{base}/gate", headers=BA).json()
    assert "operations" not in str(gate)


def test_old_non_phase_stakeholders_are_hidden_and_not_sent_questions(
    db_client: TestClient, team: Any, req: Any, db_session: Session
) -> None:
    """Stakeholders added before the phase roles were narrowed (e.g. operations) are not shown
    on the stakeholder screen and are dropped when questions are sent."""
    base = f"/api/v1/requirements/{req['id']}"
    db_client.post(f"{base}/stakeholders/suggestions/apply", headers=BA)
    old = Assignment(
        requirement_id=req["id"],
        project_id=req["project_id"],
        user_id=team["ops"],
        role="operations",
        origin="manual",
        status="assigned",
        is_mandatory=True,
        created_by=team["ba"],
        updated_by=team["ba"],
    )
    db_session.add(old)
    db_session.flush()
    view = db_client.get(f"{base}/stakeholders", headers=BA).json()
    assert "operations" not in {a["role"] for a in view["assignments"]}
    db_client.post(f"{base}/questions/from-template", headers=BA)
    r = db_client.post(f"{base}/stakeholders/send-questions", headers=BA, json={})
    assert r.status_code == 200, r.text
    db_session.refresh(old)
    assert old.status == "removed"
