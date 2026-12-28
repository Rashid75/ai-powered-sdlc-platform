from datetime import date, timedelta
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.modules.policies.contracts import PHASE_ROLES
from app.modules.policies.models import Template
from app.modules.stakeholders import contracts as stakeholders
from app.modules.stakeholders import service as stakeholders_service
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

    # Only the assignee answers: neither an editor nor another member may, they comment instead.
    for other in (BA, as_user("dev@example.test")):
        refused = db_client.post(
            f"{base}/{threshold['id']}/answers", headers=other, json={"body": "Not mine to answer"}
        )
        assert refused.status_code == 403, refused.text
        assert "add a comment instead" in refused.text
    po = as_user("po@example.test")
    ans = db_client.post(
        f"{base}/{threshold['id']}/answers", headers=po, json={"body": "Above SAR 50,000"}
    )
    assert ans.status_code == 201, ans.text
    url = f"{base}/{threshold['id']}"
    assert db_client.post(f"{url}/send-for-review", headers=po).status_code == 200
    assert db_client.post(f"{url}/final-answer/draft", headers=BA).status_code == 200
    ok = db_client.post(f"{base}/{threshold['id']}/confirm-question", headers=BA, json={})
    assert ok.json()["status"] == "confirmed"
    assert ok.json()["final_answer"] == "Above SAR 50,000"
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


def test_a_mention_on_a_question_opens_that_question(
    db_client: TestClient, team: Any, req: Any
) -> None:
    base = f"/api/v1/requirements/{req['id']}"
    q = db_client.post(
        f"{base}/questions", headers=BA, json={"text": "Daily limit?", "owner_id": str(team["po"])}
    ).json()
    db_client.post(f"{base}/questions/send", headers=BA, json={"question_ids": [q["id"]]})
    po = as_user("po@example.test")
    db_client.post(f"{base}/questions/{q['id']}/answers", headers=po, json={"body": "50,000"})
    answer = db_client.get(f"{base}/questions", headers=BA).json()[0]["answers"][0]
    for target in (("question", q["id"]), ("answer", answer["id"])):
        body = {"body": "Please check", "mentions": [str(team["ops"])]}
        body |= {"entity_type": target[0], "entity_id": target[1]}
        assert db_client.post(f"{base}/comments", headers=BA, json=body).status_code == 201
    links = [
        n["link"] for n in _unread(db_client, "ops@example.test") if "mentioned you" in n["title"]
    ]
    assert links == [f"/requirements/{req['id']}?tab=questions&q={q['id']}"] * 2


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


def test_only_the_requirement_owner_reassigns_a_sent_question(
    db_client: TestClient, team: Any, req: Any
) -> None:
    base = f"/api/v1/requirements/{req['id']}/questions"
    assert req["owner_id"] == str(team["ba"])  # the creator owns the requirement
    q = db_client.post(
        base, headers=BA, json={"text": "Daily limit?", "owner_id": str(team["po"])}
    ).json()
    # Drafts are still planned freely by any editor.
    planned = db_client.patch(
        f"{base}/{q['id']}", headers=as_user("pm@example.test"), json={"owner_id": str(team["po"])}
    )
    assert planned.status_code == 200, planned.text
    db_client.post(f"{base}/send", headers=BA, json={"question_ids": [q["id"]]})
    to_security = {"owner_id": str(team["security"])}
    # Neither the assignee nor another editor can hand a sent question on.
    for other in ("po@example.test", "pm@example.test"):
        refused = db_client.patch(f"{base}/{q['id']}", headers=as_user(other), json=to_security)
        assert refused.status_code == 403, refused.text
        assert "Only the requirement owner can reassign" in refused.text
    moved = db_client.patch(f"{base}/{q['id']}", headers=BA, json=to_security)
    assert moved.status_code == 200, moved.text
    assert moved.json()["owner_id"] == str(team["security"])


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


def _answered_question(db_client: TestClient, team: Any, req: Any) -> tuple[str, dict[str, Any]]:
    base = f"/api/v1/requirements/{req['id']}/questions"
    q = db_client.post(
        base, headers=BA, json={"text": "Daily limit?", "owner_id": str(team["po"])}
    ).json()
    db_client.post(f"{base}/send", headers=BA, json={"question_ids": [q["id"]]})
    po = as_user("po@example.test")
    ans = db_client.post(f"{base}/{q['id']}/answers", headers=po, json={"body": "SAR 50,000"})
    assert ans.status_code == 201, ans.text
    sent = db_client.post(f"{base}/{q['id']}/send-for-review", headers=po)
    assert sent.status_code == 200, sent.text
    return base, {**q, "answer_id": ans.json()["id"]}


def test_members_reply_to_an_answer(db_client: TestClient, team: Any, req: Any) -> None:
    _, q = _answered_question(db_client, team, req)
    comments = f"/api/v1/requirements/{req['id']}/comments"
    reply = {"entity_type": "answer", "entity_id": q["answer_id"], "body": "Per day, per user?"}
    r = db_client.post(comments, headers=as_user("dev@example.test"), json=reply)
    assert r.status_code == 201, r.text
    listed = db_client.get(
        comments, headers=BA, params={"entity_type": "answer", "entity_id": q["answer_id"]}
    ).json()
    assert [c["body"] for c in listed] == ["Per day, per user?"]
    # A reply must target an answer of this requirement.
    stray = {**reply, "entity_id": str(team["po"])}
    assert db_client.post(comments, headers=BA, json=stray).status_code == 422


def test_ai_drafts_reviewers_edit_and_the_owner_confirms(
    db_client: TestClient,
    team: Any,
    req: Any,
    monkeypatch: pytest.MonkeyPatch,
    db_session: Session,
) -> None:
    base, q = _answered_question(db_client, team, req)
    comments = f"/api/v1/requirements/{req['id']}/comments"
    db_client.post(
        comments,
        headers=as_user("security@example.test"),
        json={"entity_type": "answer", "entity_id": q["answer_id"], "body": "Per user, per day"},
    )
    db_client.post(
        comments,
        headers=as_user("qa@example.test"),
        json={"entity_type": "question", "entity_id": q["id"], "body": "Weekends too"},
    )
    seen: dict[str, Any] = {}
    real_execute = stakeholders_service.ai.execute

    def spy(*args: Any, **kwargs: Any) -> Any:
        seen.update(kwargs)
        return real_execute(*args, **kwargs)

    monkeypatch.setattr(stakeholders_service.ai, "execute", spy)
    url = f"{base}/{q['id']}"
    dev, po = as_user("dev@example.test"), as_user("po@example.test")
    # Nothing to confirm before the AI has drafted.
    early = db_client.post(f"{url}/confirm-question", headers=BA, json={})
    assert early.status_code == 409
    assert "with AI first" in early.text

    # Only the requirement owner asks the AI for a draft; it is kept on the question.
    for other in (dev, po):
        assert db_client.post(f"{url}/final-answer/draft", headers=other).status_code == 403
    drafted = db_client.post(f"{url}/final-answer/draft", headers=BA)
    assert drafted.status_code == 200, drafted.text
    assert drafted.json()["final_draft"] == "SAR 50,000"
    assert drafted.json()["final_draft_model"] == "fake-model"
    assert drafted.json()["status"] == "answered"
    assert (seen["task_key"], seen["step"]) == ("requirement_analysis", "answer_synthesis")
    for said in ("SAR 50,000", "Reply to answer 1 by Security: Per user, per day", "Weekends too"):
        assert said in seen["prompt"]

    # A reviewer adds their input to the draft; members who are not editors cannot.
    edit = {"final_answer": "SAR 50,000 per user per day"}
    assert db_client.patch(f"{url}/final-answer/draft", headers=dev, json=edit).status_code == 403
    edited = db_client.patch(f"{url}/final-answer/draft", headers=po, json=edit)
    assert edited.json()["final_draft"] == edit["final_answer"]

    # Only the requirement owner (the BA who created it) confirms.
    refused = db_client.post(f"{url}/confirm-question", headers=po, json={})
    assert refused.status_code == 403
    assert "Only the person who confirms" in refused.text
    final = {"final_answer": "SAR 50,000 per user per day, weekends included"}
    ok = db_client.post(f"{url}/confirm-question", headers=BA, json=final)
    assert ok.status_code == 200, ok.text
    assert ok.json()["status"] == "confirmed"
    assert ok.json()["final_answer"] == final["final_answer"]
    assert ok.json()["final_answer_ai_drafted"] is True
    # Later stages use the confirmed final answer.
    used = stakeholders.questions_with_answers(db_session, UUID(req["id"]))
    assert [x.accepted_answer for x in used if x.key == q["key"]] == [final["final_answer"]]
    # Only the owner reopens; reopening clears the final answer and the draft.
    why = {"reason": "Say whether the limit is per payment"}
    assert db_client.post(f"{url}/reopen", headers=po, json=why).status_code == 403
    reopened = db_client.post(f"{url}/reopen", headers=BA, json=why).json()
    assert (reopened["status"], reopened["final_answer"], reopened["final_draft"]) == (
        "open",
        None,
        None,
    )


def test_the_assignee_sends_for_review_and_the_owner_can_reopen(
    db_client: TestClient, team: Any, req: Any
) -> None:
    base = f"/api/v1/requirements/{req['id']}/questions"
    q = db_client.post(
        base, headers=BA, json={"text": "Daily limit?", "owner_id": str(team["po"])}
    ).json()
    db_client.post(f"{base}/send", headers=BA, json={"question_ids": [q["id"]]})
    url, po = f"{base}/{q['id']}", as_user("po@example.test")
    # Nothing to send before answering.
    assert db_client.post(f"{url}/send-for-review", headers=po).status_code == 409
    # The assignee can answer more than once; the question stays with them until they send it.
    for body in ("SAR 50,000", "Per user, per day"):
        assert db_client.post(f"{url}/answers", headers=po, json={"body": body}).status_code == 201
    assert db_client.get(base, headers=BA).json()[0]["status"] == "open"
    assert db_client.post(f"{url}/final-answer/draft", headers=BA).status_code == 409
    # Only the assignee sends it for review; the requirement owner is told.
    assert db_client.post(f"{url}/send-for-review", headers=BA).status_code == 403
    sent = db_client.post(f"{url}/send-for-review", headers=po)
    assert sent.json()["status"] == "answered"
    note = next(
        n for n in _unread(db_client, "ba@example.test") if "ready for review" in n["title"]
    )
    # It opens the question itself, not the list of questions.
    assert note["link"] == f"/requirements/{req['id']}?tab=questions&q={sent.json()['id']}"
    # In review: no more answers until the owner reopens it for the assignee.
    late = {"body": "One more thing"}
    assert db_client.post(f"{url}/answers", headers=po, json=late).status_code == 409
    # Reopening needs a reason; the assignee sees it and it stays in the discussion.
    assert db_client.post(f"{url}/reopen", headers=BA, json={}).status_code == 422
    why = {"reason": "Is it per user or per account?"}
    assert db_client.post(f"{url}/reopen", headers=BA, json=why).json()["status"] == "open"
    told = [n for n in _unread(db_client, "po@example.test") if "reopened" in n["title"]]
    assert [n["body"] for n in told] == ["Is it per user or per account?"]
    # It goes into the reopen history, not the discussion.
    thread = db_client.get(
        f"/api/v1/requirements/{req['id']}/comments",
        headers=BA,
        params={"entity_type": "question", "entity_id": q["id"]},
    ).json()
    assert thread == []
    history = db_client.get(base, headers=BA).json()[0]["reopens"]
    assert [(r["reason"], r["from_status"]) for r in history] == [
        ("Is it per user or per account?", "answered")
    ]
    assert history[0]["by_name"]
    assert db_client.post(f"{url}/answers", headers=po, json=late).status_code == 201


def test_the_assignee_gets_ai_help_writing_an_answer(
    db_client: TestClient, team: Any, req: Any
) -> None:
    base = f"/api/v1/requirements/{req['id']}/questions"
    q = db_client.post(
        base, headers=BA, json={"text": "Daily limit?", "owner_id": str(team["po"])}
    ).json()
    db_client.post(f"{base}/send", headers=BA, json={"question_ids": [q["id"]]})
    url, po = f"{base}/{q['id']}", as_user("po@example.test")
    # Only the assignee asks for help.
    assert db_client.post(f"{url}/answers/assist", headers=BA, json={}).status_code == 403
    # The draft is built from their notes...
    notes = db_client.post(f"{url}/answers/assist", headers=po, json={"notes": "SAR 50,000"})
    assert notes.json()["answer"] == "SAR 50,000"
    # ...or, from nothing, leaves a gap for them to fill.
    blank = db_client.post(f"{url}/answers/assist", headers=po, json={}).json()
    assert "[confirm:" in blank["answer"]
    assert blank["needs_your_input"]
    # A gap left in the text cannot be submitted.
    gap = {"body": blank["answer"], "ai_assisted": True}
    assert db_client.post(f"{url}/answers", headers=po, json=gap).status_code == 422
    done = {"body": "SAR 50,000 per day", "ai_assisted": True}
    assert db_client.post(f"{url}/answers", headers=po, json=done).json()["ai_assisted"] is True


def test_the_owner_never_confirms_their_own_answer(
    db_client: TestClient, team: Any, req: Any
) -> None:
    # The BA owns the requirement here and is also the one asked; the question was sent by the
    # PM, so the PM confirms instead.
    base = f"/api/v1/requirements/{req['id']}/questions"
    pm = as_user("pm@example.test")
    q = db_client.post(
        base, headers=BA, json={"text": "Daily limit?", "owner_id": str(team["ba"])}
    ).json()
    sent = db_client.post(f"{base}/send", headers=pm, json={"question_ids": [q["id"]]})
    assert sent.status_code == 200, sent.text
    url = f"{base}/{q['id']}"
    db_client.post(f"{url}/answers", headers=BA, json={"body": "SAR 50,000"})
    db_client.post(f"{url}/send-for-review", headers=BA)
    assert db_client.get(base, headers=BA).json()[0]["confirmer_id"] == str(team["pm"])
    assert db_client.post(f"{url}/final-answer/draft", headers=BA).status_code == 403
    assert db_client.post(f"{url}/final-answer/draft", headers=pm).status_code == 200
    assert db_client.post(f"{url}/confirm-question", headers=BA, json={}).status_code == 403
    assert db_client.post(f"{url}/confirm-question", headers=pm, json={}).status_code == 200


def test_an_answer_sent_for_review_is_a_task_for_whoever_confirms_it(
    db_client: TestClient, team: Any, req: Any
) -> None:
    base = f"/api/v1/requirements/{req['id']}/questions"
    people = {n: as_user(f"{n}@example.test") for n in ("ba", "pm", "po", "admin")}

    def reviews(who: str) -> list[dict[str, Any]]:
        items = db_client.get("/api/v1/me/tasks", headers=people[who]).json()["items"]
        return [t for t in items if t["kind"] == "review_answer"]

    def ask(owner: str) -> str:
        body = {"text": "Daily limit?", "owner_id": str(team[owner])}
        q = db_client.post(base, headers=BA, json=body).json()
        db_client.post(f"{base}/send", headers=people["pm"], json={"question_ids": [q["id"]]})
        url = f"{base}/{q['id']}"
        db_client.post(f"{url}/answers", headers=people[owner], json={"body": "SAR 50,000"})
        return str(q["id"])

    # The BA owns the requirement, so an answer from the PO waits for the BA and nobody else.
    first = ask("po")
    assert reviews("ba") == []  # not before it is sent for review
    db_client.post(f"{base}/{first}/send-for-review", headers=people["po"])
    [task] = reviews("ba")
    assert task["title"].startswith("Review ")
    assert "Q-01: Daily limit?" in task["title"]
    assert task["link"] == f"/requirements/{req['id']}?tab=questions&q={first}"
    assert task["due_date"] is None  # the due date was for answering
    assert (task["question_key"], bool(task["answered_by"])) == ("Q-01", True)
    assert task["answered_at"]
    assert [reviews(n) for n in ("pm", "po", "admin")] == [[], [], []]

    # Reopening gives it back to the assignee; sending it again brings the task back.
    why = {"reason": "Per user or per account?"}
    db_client.post(f"{base}/{first}/reopen", headers=BA, json=why)
    assert reviews("ba") == []
    db_client.post(f"{base}/{first}/answers", headers=people["po"], json={"body": "Per user"})
    db_client.post(f"{base}/{first}/send-for-review", headers=people["po"])
    assert len(reviews("ba")) == 1

    # The BA's own answer waits for the PM who sent the question, never for the BA.
    second = ask("ba")
    db_client.post(f"{base}/{second}/send-for-review", headers=BA)
    assert [t["link"].endswith(second) for t in reviews("pm")] == [True]
    assert len(reviews("ba")) == 1

    # Confirming finishes the task.
    db_client.post(f"{base}/{first}/final-answer/draft", headers=BA)
    done = db_client.post(f"{base}/{first}/confirm-question", headers=BA, json={})
    assert done.status_code == 200, done.text
    assert reviews("ba") == []


def test_only_the_requirement_owner_sets_a_question_due_date(
    db_client: TestClient, team: Any, req: Any
) -> None:
    base = f"/api/v1/requirements/{req['id']}/questions"
    q = db_client.post(
        base, headers=BA, json={"text": "Which currencies?", "owner_id": str(team["security"])}
    ).json()
    db_client.post(f"{base}/send", headers=BA, json={"question_ids": [q["id"]]})
    due = (date.today() + timedelta(days=7)).isoformat()

    # The product owner can manage stakeholders but did not start this requirement.
    po = db_client.patch(
        f"{base}/{q['id']}", headers=as_user("po@example.test"), json={"due_date": due}
    )
    assert po.status_code == 403
    assert "requirement owner" in po.text
    past = (date.today() - timedelta(days=1)).isoformat()
    assert (
        db_client.patch(f"{base}/{q['id']}", headers=BA, json={"due_date": past}).status_code == 409
    )

    ok = db_client.patch(f"{base}/{q['id']}", headers=BA, json={"due_date": due})
    assert ok.status_code == 200, ok.text
    assert ok.json()["due_date"] == due
    assert any("due date is now" in n["title"] for n in _unread(db_client, "security@example.test"))
    cleared = db_client.patch(f"{base}/{q['id']}", headers=BA, json={"due_date": None})
    assert cleared.json()["due_date"] is None


def test_the_owner_answering_their_own_question_confirms_it_directly(
    db_client: TestClient, team: Any, req: Any
) -> None:
    # The BA owns the requirement, sent the question and is asked it: nobody else would review
    # it, so the answer is final at once.
    base = f"/api/v1/requirements/{req['id']}/questions"
    q = db_client.post(
        base, headers=BA, json={"text": "Daily limit?", "owner_id": str(team["ba"])}
    ).json()
    db_client.post(f"{base}/send", headers=BA, json={"question_ids": [q["id"]]})
    url = f"{base}/{q['id']}"
    gap = db_client.post(f"{url}/answers/final", headers=BA, json={"body": "[confirm: limit]"})
    assert gap.status_code == 422
    ok = db_client.post(f"{url}/answers/final", headers=BA, json={"body": "SAR 50,000"})
    assert ok.status_code == 200, ok.text
    done = ok.json()
    assert done["status"] == "confirmed"
    assert done["final_answer"] == "SAR 50,000"
    assert done["final_answer_ai_drafted"] is False
    assert [a["body"] for a in done["answers"]] == ["SAR 50,000"]
    again = db_client.post(f"{url}/answers/final", headers=BA, json={"body": "SAR 60,000"})
    assert again.status_code == 409
    # The owner can still reopen it, and then answer again in one step.
    reopened = db_client.post(f"{url}/reopen", headers=BA, json={"reason": "Limit changed"})
    assert reopened.status_code == 200, reopened.text
    redo = db_client.post(f"{url}/answers/final", headers=BA, json={"body": "SAR 60,000"})
    assert redo.json()["final_answer"] == "SAR 60,000"


def test_only_the_owner_with_no_other_confirmer_answers_as_final(
    db_client: TestClient, team: Any, req: Any
) -> None:
    base = f"/api/v1/requirements/{req['id']}/questions"
    po, pm = as_user("po@example.test"), as_user("pm@example.test")
    # Someone else's question: the assignee is not the owner.
    theirs = db_client.post(
        base, headers=BA, json={"text": "Who approves?", "owner_id": str(team["po"])}
    ).json()
    # The owner's question, but the PM sent it, so the PM confirms.
    mine = db_client.post(
        base, headers=BA, json={"text": "Daily limit?", "owner_id": str(team["ba"])}
    ).json()
    db_client.post(f"{base}/send", headers=BA, json={"question_ids": [theirs["id"]]})
    db_client.post(f"{base}/send", headers=pm, json={"question_ids": [mine["id"]]})
    body = {"body": "An answer"}
    assert (
        db_client.post(f"{base}/{theirs['id']}/answers/final", headers=po, json=body).status_code
        == 403
    )
    assert (
        db_client.post(f"{base}/{mine['id']}/answers/final", headers=BA, json=body).status_code
        == 403
    )
    # Nothing was saved by the refused calls.
    assert all(not q["answers"] for q in db_client.get(base, headers=BA).json())
