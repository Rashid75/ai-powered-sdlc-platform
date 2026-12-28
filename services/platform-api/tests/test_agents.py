from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.ai_providers.models import UsageRecord
from app.modules.projects.models import Project
from tests import fake_ai
from tests.factories import as_user, make_team, make_user

pytestmark = pytest.mark.db

BA = as_user("ba@example.test")
ADMIN = as_user("admin@example.test")
PO = as_user("po@example.test")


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
            "description": "Corporate users upload a payroll file. The approver must approve "
            "the batch before payment. It should be fast and secure.",
            "requirement_type": "payment_workflow",
        },
    )
    assert r.status_code == 201, r.text
    data: dict[str, Any] = r.json()
    return data


def _run(client: TestClient, req: Any, agent: str, headers: dict[str, str] = BA) -> Any:
    r = client.post(
        f"/api/v1/requirements/{req['id']}/agent-runs", headers=headers, json={"agent_key": agent}
    )
    return r


def _latest(client: TestClient, req: Any) -> dict[str, Any]:
    runs = client.get(f"/api/v1/requirements/{req['id']}/agent-runs", headers=BA).json()
    detail: dict[str, Any] = client.get(f"/api/v1/agent-runs/{runs[0]['id']}", headers=BA).json()
    return detail


def test_agents_are_listed_with_explicit_tools(db_client: TestClient, team: Any) -> None:
    agents = db_client.get("/api/v1/agents", headers=BA).json()
    assert {a["key"] for a in agents} == {
        "requirement_analyst",
        "answer_checker",
        "requirement_engineer",
        "quality_checker",
    }
    assert all(t.startswith("read_") for a in agents for t in a["context_tools"])


def test_analyst_stores_findings_and_draft_questions(
    db_client: TestClient, team: Any, req: Any
) -> None:
    assert _run(db_client, req, "requirement_analyst").status_code == 202
    run = _latest(db_client, req)
    assert run["status"] == "succeeded", run["error"]
    assert (run["provider_kind"], run["model_id"]) == ("openai_compatible", "fake-model")
    assert run["cost_usd"] is None  # the model has no price: unknown, not zero
    findings = db_client.get(f"/api/v1/requirements/{req['id']}/findings", headers=BA).json()
    kinds = {f["kind"] for f in findings}
    assert {"gap", "ambiguity", "risk"} <= kinds
    assert all(f["origin"] == "ai" for f in findings)
    questions = db_client.get(f"/api/v1/requirements/{req['id']}/questions", headers=BA).json()
    assert questions
    # AI never sends questions on its own under the default template authority.
    assert all(q["status"] == "draft" and q["origin"] == "ai" for q in questions)


def test_rerunning_the_analyst_adds_nothing_twice(
    db_client: TestClient, team: Any, req: Any
) -> None:
    base = f"/api/v1/requirements/{req['id']}"
    assert _run(db_client, req, "requirement_analyst").status_code == 202
    findings = db_client.get(f"{base}/findings", headers=BA).json()
    questions = db_client.get(f"{base}/questions", headers=BA).json()
    assert _run(db_client, req, "requirement_analyst").status_code == 202
    assert _latest(db_client, req)["status"] == "succeeded"
    assert len(db_client.get(f"{base}/findings", headers=BA).json()) == len(findings)
    assert len(db_client.get(f"{base}/questions", headers=BA).json()) == len(questions)


def test_engineer_output_is_unconfirmed_suggestions(
    db_client: TestClient, team: Any, req: Any
) -> None:
    _run(db_client, req, "requirement_engineer")
    run = _latest(db_client, req)
    assert run["status"] == "succeeded", run["error"]
    items = db_client.get(f"/api/v1/requirements/{req['id']}/items", headers=BA).json()
    assert {"user_story", "acceptance_criterion", "nfr", "business_rule"} <= {
        i["item_type"] for i in items
    }
    assert all(i["confirmation_state"] == "ai_suggestion" for i in items)
    assert all(i["agent_run_id"] == run["id"] for i in items)
    assert all(i["sources"] for i in items)


def _generates(monkeypatch: pytest.MonkeyPatch, *answers: Any) -> list[str]:
    """The AI gives these item lists in turn; returns the prompts it was sent."""
    prompts: list[str] = []

    def answer(prompt: str) -> dict[str, Any]:
        prompts.append(prompt)
        return {"summary": "Drafted.", "items": answers[len(prompts) - 1]}

    monkeypatch.setitem(fake_ai.ANSWERS, "GenerationOutput", answer)
    return prompts


def _item(ref: str, kind: str, parent: str | None, **body: str) -> dict[str, Any]:
    return {
        "ref": ref,
        "item_type": kind,
        "title": f"Title {ref}",
        "body": body,
        "section": None,
        "parent_ref": parent,
        "confidence": 0.6,
        "sources": [],
    }


STORY = {"as_a": "learner", "i_want": "a reminder", "so_that": "I practise"}


def test_every_story_gets_a_functional_requirement(
    db_client: TestClient, team: Any, req: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = f"/api/v1/requirements/{req['id']}/items"
    # The first draft covers one of two stories (listed before its story); the AI is asked again
    # for the other only, and anything else it adds is left out.
    prompts = _generates(
        monkeypatch,
        [
            _item("fr1", "functional_requirement", "us1", detail="Send it at the set hour"),
            _item("us1", "user_story", None, **STORY),
            _item("us2", "user_story", None, **STORY),
        ],
        [
            _item("fr1", "functional_requirement", "us2", detail="Show the trend"),
            _item("fr2", "functional_requirement", "us1", detail="Not asked for"),
            _item("br1", "business_rule", None, detail="Not asked for"),
        ],
    )
    _run(db_client, req, "requirement_engineer")
    assert _latest(db_client, req)["status"] == "succeeded"
    assert len(prompts) == 2
    items = db_client.get(url, headers=BA).json()
    keys = {i["id"]: i["key"] for i in items}
    functional = [
        (keys[i["parent_id"]], i["body"]["detail"])
        for i in items
        if i["item_type"] == "functional_requirement"
    ]
    assert functional == [("US-001", "Send it at the set hour"), ("US-002", "Show the trend")]
    assert len(items) == 4

    # A later run sees both stories covered, so it does not ask twice, and it can add criteria
    # to a story that already exists.
    again = _generates(
        monkeypatch,
        [_item("ac1", "acceptance_criterion", "US-002", given="a", when="b", then="c")],
    )
    _run(db_client, req, "requirement_engineer")
    assert len(again) == 1
    added = [
        i for i in db_client.get(url, headers=BA).json() if i["item_type"] == "acceptance_criterion"
    ]
    assert [keys[i["parent_id"]] for i in added] == ["US-002"]


def test_a_failed_follow_up_keeps_the_first_draft(
    db_client: TestClient, team: Any, req: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    prompts = _generates(
        monkeypatch, [_item("us1", "user_story", None, **STORY)], [{"not": "an item"}]
    )
    _run(db_client, req, "requirement_engineer")
    assert len(prompts) == 2
    assert _latest(db_client, req)["status"] == "succeeded"
    items = db_client.get(f"/api/v1/requirements/{req['id']}/items", headers=BA).json()
    assert [i["item_type"] for i in items] == ["user_story"]


def test_requester_cannot_confirm_own_ai_suggestions(
    db_client: TestClient, team: Any, req: Any, db_session: Session
) -> None:
    _run(db_client, req, "requirement_engineer")
    base = f"/api/v1/requirements/{req['id']}/items"
    items = db_client.get(base, headers=BA).json()
    assert all(i["created_by"] == items[0]["created_by"] for i in items)
    ids = [i["id"] for i in items[:2]]
    blocked = db_client.post(f"{base}/confirm", headers=BA, json={"item_ids": ids})
    assert blocked.status_code == 403
    assert "another editor" in blocked.json()["error"]["message"]
    # Nothing was confirmed by the blocked attempt.
    after = {i["id"]: i for i in db_client.get(base, headers=BA).json()}
    assert all(after[i]["confirmation_state"] == "ai_suggestion" for i in ids)
    # A different editor confirms; the requester may still reject their own suggestions.
    ok = db_client.post(f"{base}/confirm", headers=PO, json={"item_ids": [ids[0]]})
    assert ok.status_code == 200, ok.text
    assert ok.json()[0]["confirmed_by_name"] == "Po"
    rejected = db_client.post(
        f"{base}/reject", headers=BA, json={"item_ids": [ids[1]], "reason": "Not needed"}
    )
    assert rejected.status_code == 200


def test_quality_agent(db_client: TestClient, team: Any, req: Any) -> None:
    _run(db_client, req, "requirement_engineer")
    _run(db_client, req, "quality_checker")
    reports = db_client.get(f"/api/v1/requirements/{req['id']}/quality", headers=BA).json()
    assert len(reports) == 1
    assert reports[0]["overall_score"] < 80  # nothing confirmed yet


def _confirm_answer(client: TestClient, team: Any, req: Any, text: str, answer: str) -> Any:
    """A question sent to the PO, answered and confirmed by the requirement owner (the BA)."""
    base = f"/api/v1/requirements/{req['id']}/questions"
    q = client.post(base, headers=BA, json={"text": text, "owner_id": str(team["po"])}).json()
    client.post(f"{base}/send", headers=BA, json={"question_ids": [q["id"]]})
    _finish_answer(client, req, q["id"], answer)
    return q


def _finish_answer(client: TestClient, req: Any, qid: str, answer: str) -> None:
    url = f"/api/v1/requirements/{req['id']}/questions/{qid}"
    assert client.post(f"{url}/answers", headers=PO, json={"body": answer}).status_code == 201
    assert client.post(f"{url}/send-for-review", headers=PO).status_code == 200
    assert client.post(f"{url}/final-answer/draft", headers=BA).status_code == 200
    r = client.post(f"{url}/confirm-question", headers=BA, json={"final_answer": answer})
    assert r.status_code == 200, r.text


def _ai_says(monkeypatch: pytest.MonkeyPatch, **output: Any) -> None:
    """Make the model return this output for the answer checker."""
    out = {"summary": "Checked.", "conflicts": [], "undecided": [], **output}
    monkeypatch.setitem(fake_ai.ANSWERS, "AnswerCheckOutput", lambda prompt: out)


def _conflict(*positions: tuple[str, str], title: str = "How far back?") -> dict[str, Any]:
    return {
        "title": title,
        "description": "Both cannot be true.",
        "positions": [{"question_key": k, "position": p} for k, p in positions],
    }


def test_answer_checker_needs_every_answer_confirmed(
    db_client: TestClient, team: Any, req: Any
) -> None:
    none_yet = _run(db_client, req, "answer_checker")
    assert none_yet.status_code == 409
    assert "no confirmed answers" in none_yet.json()["error"]["message"]
    _confirm_answer(db_client, team, req, "Daily limit?", "SAR 50,000")
    db_client.post(
        f"/api/v1/requirements/{req['id']}/questions", headers=BA, json={"text": "Which formats?"}
    )
    assert (
        "Confirm every answer" in _run(db_client, req, "answer_checker").json()["error"]["message"]
    )


def test_answer_checker_finds_undecided_wording_and_a_follow_up_settles_it(
    db_client: TestClient, team: Any, req: Any
) -> None:
    base = f"/api/v1/requirements/{req['id']}"
    _confirm_answer(db_client, team, req, "Daily limit?", "To be agreed with compliance.")
    _confirm_answer(db_client, team, req, "Which currency?", "SAR only")
    assert _run(db_client, req, "answer_checker").status_code == 202
    assert _latest(db_client, req)["status"] == "succeeded", _latest(db_client, req)["error"]
    [w] = db_client.get(f"{base}/conflicts", headers=BA).json()
    assert (w["kind"], w["status"], w["origin"]) == ("undecided", "open", "ai")
    # A follow-up is a real question: sent now, and the spec waits for it.
    url = f"{base}/conflicts/{w['id']}"
    body = {"text": "What is the daily limit in SAR?", "owner_id": str(team["compliance"])}
    assert db_client.post(f"{url}/follow-up", headers=PO, json={}).status_code == 422
    dev = as_user("dev@example.test")
    assert db_client.post(f"{url}/follow-up", headers=dev, json=body).status_code == 403
    outsider = {**body, "owner_id": str(team["outsider"])}
    assert db_client.post(f"{url}/follow-up", headers=BA, json=outsider).status_code == 422
    decision = {"title": "Limit", "decision": "SAR 1", "conflict_id": w["id"]}
    assert db_client.post(f"{base}/decisions", headers=BA, json=decision).status_code == 409
    done = db_client.post(f"{url}/follow-up", headers=BA, json=body)
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "resolved"
    asked = {q["id"]: q for q in db_client.get(f"{base}/questions", headers=BA).json()}[
        done.json()["follow_up_question_id"]
    ]
    assert (asked["status"], asked["owner_id"]) == ("open", str(team["compliance"]))
    assert asked["is_mandatory"]
    assert _run(db_client, req, "answer_checker").status_code == 409
    assert db_client.post(f"{url}/follow-up", headers=BA, json=body).status_code == 409


def test_answer_checker_conflicts_are_warnings_a_person_settles(
    db_client: TestClient, team: Any, req: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = f"/api/v1/requirements/{req['id']}"
    first = _confirm_answer(db_client, team, req, "How far back?", "7 years")
    _confirm_answer(db_client, team, req, "Maximum period?", "Only the last 3 years")
    _confirm_answer(db_client, team, req, "Which currency?", "SAR only")
    real = _conflict(("Q-01", "7 years"), ("Q-02", "3 years"))
    _ai_says(
        monkeypatch,
        conflicts=[
            real,
            _conflict(("Q-01", "7 years"), ("Q-99", "Invented"), title="Unknown question"),
            _conflict(("Q-03", "SAR"), ("Q-03", "Also SAR"), title="One question only"),
        ],
    )
    _run(db_client, req, "answer_checker")
    assert "Stored 1 possible conflicts" in _latest(db_client, req)["summary"]
    [w] = db_client.get(f"{base}/conflicts", headers=BA).json()
    assert [p["question_key"] for p in w["positions"]] == ["Q-01", "Q-02"]
    assert w["positions"][0]["user_id"] == str(team["po"])

    def gate() -> dict[str, Any]:
        checks = db_client.get(f"{base}/gate", headers=BA).json()
        checks = checks["checks"] if isinstance(checks, dict) else checks
        return next(c for c in checks if c["key"] == "conflicts")

    # An AI warning never blocks approval, but the gate says it was not looked at.
    assert gate()["passed"]
    assert "1 AI warnings" in gate()["detail"]
    url = f"{base}/conflicts/{w['id']}"
    dev = as_user("dev@example.test")
    assert (
        db_client.post(f"{url}/dismiss", headers=dev, json={"reason": "False alarm"}).status_code
        == 403
    )
    assert db_client.post(f"{url}/dismiss", headers=BA, json={"reason": ""}).status_code == 422
    body = {"text": "Which one is it?", "owner_id": str(team["po"])}
    assert db_client.post(f"{url}/follow-up", headers=BA, json=body).status_code == 409
    done = db_client.post(f"{url}/dismiss", headers=BA, json={"reason": "Different things"})
    assert done.status_code == 200, done.text
    assert (done.json()["status"], done.json()["resolution_note"]) == (
        "dismissed",
        "Different things",
    )
    # Checking again does not bring a dismissed warning back...
    _run(db_client, req, "answer_checker")
    assert len(db_client.get(f"{base}/conflicts", headers=BA).json()) == 1
    # ...until one of its answers changes.
    reopen = f"{base}/questions/{first['id']}/reopen"
    assert db_client.post(reopen, headers=BA, json={"reason": "Check again"}).status_code == 200
    _finish_answer(db_client, req, first["id"], "10 years")
    _run(db_client, req, "answer_checker")
    rows = db_client.get(f"{base}/conflicts", headers=BA).json()
    assert [c["status"] for c in rows] == ["dismissed", "open"]
    # A decision settles it.
    d = {
        "title": "Period",
        "decision": "3 years",
        "rationale": "Cost",
        "conflict_id": rows[1]["id"],
    }
    assert db_client.post(f"{base}/decisions", headers=BA, json=d).status_code == 201
    assert "AI warnings" not in gate()["detail"]


def test_open_warnings_are_replaced_when_their_answer_changed(
    db_client: TestClient, team: Any, req: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = f"/api/v1/requirements/{req['id']}"
    first = _confirm_answer(db_client, team, req, "How far back?", "7 years")
    _confirm_answer(db_client, team, req, "Maximum period?", "3 years")
    _ai_says(monkeypatch, conflicts=[_conflict(("Q-01", "7 years"), ("Q-02", "3 years"))])
    _run(db_client, req, "answer_checker")
    reopen = f"{base}/questions/{first['id']}/reopen"
    db_client.post(reopen, headers=BA, json={"reason": "Align with Q-02"})
    _finish_answer(db_client, req, first["id"], "3 years")
    _ai_says(monkeypatch)
    _run(db_client, req, "answer_checker")
    [w] = db_client.get(f"{base}/conflicts", headers=BA).json()
    assert w["status"] == "dismissed"
    assert "answer changed" in w["resolution_note"].lower()


def test_run_permissions_and_authority(db_client: TestClient, team: Any, req: Any) -> None:
    assert (
        _run(db_client, req, "requirement_analyst", as_user("dev@example.test")).status_code == 403
    )
    assert _run(db_client, req, "nope").status_code == 404
    db_client.patch(
        "/api/v1/admin/agents/requirement_engineer", headers=ADMIN, json={"is_enabled": False}
    )
    assert _run(db_client, req, "requirement_engineer").status_code == 409


def test_classification_guard_blocks_unapproved_provider(
    db_client: TestClient,
    team: Any,
    req: Any,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_SECRET_AI_ANTHROPIC_TEST", "synthetic-test-key")
    monkeypatch.setenv("APP_SECRET_HOSTS_AI_ANTHROPIC_TEST", "api.anthropic.com")
    make_user(db_session, "admin2@example.test", roles=["administrator"])
    second = as_user("admin2@example.test")

    def approve(r: Any) -> None:
        assert r.status_code == 202, r.text
        ok = db_client.post(
            f"/api/v1/admin/ai/changes/{r.json()['id']}/approve", headers=second, json={}
        )
        assert ok.status_code == 200, ok.text

    provider = db_client.post(
        "/api/v1/admin/ai/providers",
        headers=ADMIN,
        json={
            "name": "Claude (test)",
            "kind": "anthropic",
            "secret_ref": "AI_ANTHROPIC_TEST",
            "data_residency": "Outside KSA/UAE/Bahrain",
        },
    )
    assert provider.status_code == 201, provider.text
    assert provider.json()["max_classification"] == "internal"
    approve(
        db_client.patch(
            f"/api/v1/admin/ai/providers/{provider.json()['id']}",
            headers=ADMIN,
            json={"is_enabled": True},
        )
    )
    raise_without_reason = db_client.patch(
        f"/api/v1/admin/ai/providers/{provider.json()['id']}",
        headers=ADMIN,
        json={"max_classification": "confidential"},
    )
    assert raise_without_reason.status_code == 422
    model = db_client.post(
        "/api/v1/admin/ai/models",
        headers=ADMIN,
        json={
            "provider_id": provider.json()["id"],
            "model_id": "claude-opus-5-5",
            "display_name": "Claude Opus 5.5",
            "effort": "medium",
        },
    ).json()
    approve(
        SimpleNamespace(
            status_code=202,
            text="",
            json=lambda: db_client.put(
                "/api/v1/admin/ai/tasks/requirement_analysis",
                headers=ADMIN,
                json={"model_pk": model["id"]},
            ).json()["pending"][0],
        )
    )
    project = db_session.get(Project, team["project"])
    assert project is not None
    assert project.data_classification == "confidential"
    _run(db_client, req, "requirement_analyst")
    run = _latest(db_client, req)
    assert run["status"] == "failed"
    assert "approved only up to 'internal'" in run["error"]
    usage = db_session.scalars(select(UsageRecord).where(UsageRecord.status == "blocked")).all()
    assert [u.error_code for u in usage] == ["classification"]


def test_admin_ai_endpoints_require_permission(db_client: TestClient, team: Any) -> None:
    assert db_client.get("/api/v1/admin/ai/providers", headers=BA).status_code == 403
    providers = db_client.get("/api/v1/admin/ai/providers", headers=ADMIN).json()
    assert [p["name"] for p in providers] == ["Fake AI (test)"]  # none is built in
    assert db_client.get("/api/v1/admin/ai/tasks", headers=BA).status_code == 403


def test_abandoned_run_does_not_block_new_runs(
    db_client: TestClient, team: Any, req: Any, db_session: Session
) -> None:
    from datetime import UTC, datetime, timedelta

    from app.modules.agents.models import AgentRun

    _run(db_client, req, "requirement_analyst")
    stuck = db_session.scalars(select(AgentRun)).one()
    stuck.status = "queued"
    stuck.created_at = datetime.now(UTC) - timedelta(minutes=10)
    db_session.flush()
    assert _run(db_client, req, "requirement_analyst").status_code == 202
    db_session.refresh(stuck)
    assert stuck.status == "failed"
    assert stuck.error is not None
    assert "Abandoned" in stuck.error


def test_analysis_view_and_ask_stakeholder(db_client: TestClient, team: Any, req: Any) -> None:
    base = f"/api/v1/requirements/{req['id']}"
    empty = db_client.get(f"{base}/analysis", headers=BA).json()
    assert empty["run"] is None
    assert empty["findings"] == []

    assert _run(db_client, req, "requirement_analyst").status_code == 202
    view = db_client.get(f"{base}/analysis", headers=BA).json()
    assert view["run"]["status"] == "succeeded"
    # The workflow moved the requirement from intake to AI analysis (and only that far).
    moved = db_client.get(base, headers=BA).json()
    assert (moved["stage"], moved["status"]) == ("ai_analysis", req["status"])
    assert view["run"]["prompt_version"] == "analyst-v6"
    assert view["run"]["sources"] == 1  # the submission; no documents uploaded
    assert "does not yet define" in view["run"]["summary"]
    assert view["profile"]["type"] == "Payment / payroll workflow"
    assert view["profile"]["impact"] == "high"
    assert view["profile"]["impact_reason"] == "money movement"
    assert "Core banking API" in view["profile"]["systems"]
    kinds = {f["kind"] for f in view["findings"]}
    assert {"gap", "ambiguity", "risk"} <= kinds
    assert all(f["title"] for f in view["findings"])
    gaps = [f for f in view["findings"] if f["kind"] == "gap"]
    # Every gap already has a draft question linked by the analyst.
    assert all(g["question_key"] for g in gaps)
    q = view["questions"]
    assert q["drafts"] == q["mandatory"] + q["optional"]
    assert q["drafts"] >= len(gaps)

    # "Ask stakeholder" on a finding without a question drafts one, linked, and only once.
    ambiguity = next(f for f in view["findings"] if f["kind"] == "ambiguity")
    assert ambiguity["question_id"] is None
    ask = f"{base}/findings/{ambiguity['id']}/ask"
    assert db_client.post(ask, headers=as_user("dev@example.test")).status_code == 403
    first = db_client.post(ask, headers=BA)
    assert first.status_code == 201, first.text
    assert first.json()["status"] == "draft"
    again = db_client.post(ask, headers=BA)
    assert again.json()["id"] == first.json()["id"]
    after = db_client.get(f"{base}/analysis", headers=BA).json()
    linked = next(f for f in after["findings"] if f["id"] == ambiguity["id"])
    assert linked["question_key"] == first.json()["key"]
    assert after["questions"]["drafts"] == q["drafts"] + 1

    # A dismissed finding leaves the screen and cannot be asked about.
    other = next(f for f in after["findings"] if f["kind"] == "risk")
    r = db_client.patch(
        f"{base}/findings/{other['id']}",
        headers=BA,
        json={"status": "dismissed", "resolution_note": "n/a"},
    )
    assert r.status_code == 200, r.text
    assert other["id"] not in {
        f["id"] for f in db_client.get(f"{base}/analysis", headers=BA).json()["findings"]
    }
    assert db_client.post(f"{base}/findings/{other['id']}/ask", headers=BA).status_code == 409


def test_detail_items_with_other_field_names_are_kept() -> None:
    from app.modules.agents.runner import _as_detail

    assert _as_detail("business_rule", {"statement": "Max 3 years per download."}) == {
        "detail": "Max 3 years per download."
    }
    assert _as_detail("assumption", {"rule": "A", "note": "B"}) == {"detail": "A B"}
    # Structured types are never guessed: they must match their own fields.
    assert _as_detail("user_story", {"statement": "x"}) is None
    assert _as_detail("business_rule", {"count": 3}) is None
    assert _as_detail("constraint", {"detail": "No MT940 in release 1."}) == {
        "category": "business",
        "detail": "No MT940 in release 1.",
    }


def test_traceability_counts_sources_and_parent_stories_not_trace_links() -> None:
    def item(key: str, kind: str, sources: int, parent: str | None = None) -> dict[str, Any]:
        return {
            "key": key,
            "type": kind,
            "title": key,
            "body": {},
            "section": None,
            "state": "stakeholder_confirmed",
            "id": key,
            "parent_id": parent,
            "parent_key": parent,
            "source_count": sources,
        }

    out = fake_ai.quality(
        {
            "read_template": {"mandatory_sections": [], "min_quality_score": 80},
            "read_items": [
                item("US-001", "user_story", 2),
                item("AC-001", "acceptance_criterion", 1, "US-001"),
                item("AC-002", "acceptance_criterion", 1),  # no parent story
                item("BR-01", "business_rule", 0),  # cites nothing
            ],
            "read_trace_links": [],  # no delivery links yet: not held against the spec
        }
    )
    trace = next(d for d in out["dimensions"] if d["name"] == "traceability")
    assert trace["score"] == 50
    assert trace["comment"] == "2/4 items cite their source"
    flagged = {i["item_key"] for i in out["issues"] if i["text"] == "Cites no source or story"}
    assert flagged == {"AC-002", "BR-01"}


def test_confirmation_says_who_can_confirm_and_routes_the_task(
    db_client: TestClient, team: Any, req: Any
) -> None:
    # The BA owns the requirement and ran the AI, so cannot confirm its suggestions. The
    # product owner, assigned as a stakeholder, is the one to ask, and gets the task.
    _run(db_client, req, "requirement_engineer")
    url = f"/api/v1/requirements/{req['id']}"
    db_client.post(
        f"{url}/stakeholders",
        headers=BA,
        json={"user_id": str(team["po"]), "role": "product_owner"},
    )
    conf = db_client.get(f"{url}/confirmation", headers=BA).json()
    assert conf["pending"] == conf["total"] > 0
    assert conf["min_quality_score"] == 85  # the payment workflow template's minimum
    assert [p["user_id"] for p in conf["people"]] == [str(team["po"])]
    assert conf["people"][0]["roles"] == ["product_owner"]

    def confirm_tasks(headers: dict[str, str]) -> list[dict[str, Any]]:
        tasks = db_client.get("/api/v1/me/tasks", headers=headers).json()["items"]
        return [t for t in tasks if t["kind"] == "confirm_items"]

    assert confirm_tasks(BA) == []
    [task] = confirm_tasks(PO)
    assert task["link"] == f"/requirements/{req['id']}?tab=generate"
    assert task["title"].endswith(f"{conf['total']} items for you to confirm")
    assert confirm_tasks(as_user("qa@example.test")) == []

    ids = [i["id"] for i in db_client.get(f"{url}/items", headers=PO).json()]
    assert (
        db_client.post(f"{url}/items/confirm", headers=PO, json={"item_ids": ids}).status_code
        == 200
    )
    done = db_client.get(f"{url}/confirmation", headers=BA).json()
    assert (done["pending"], done["people"]) == (0, [])
    assert confirm_tasks(PO) == []


def test_without_an_involved_confirmer_anyone_able_is_suggested(
    db_client: TestClient, team: Any, req: Any
) -> None:
    _run(db_client, req, "requirement_engineer")
    conf = db_client.get(f"/api/v1/requirements/{req['id']}/confirmation", headers=BA).json()
    people = {p["user_id"] for p in conf["people"]}
    assert str(team["ba"]) not in people
    assert {str(team["po"]), str(team["qa"])} <= people
    assert str(team["dev"]) not in people
