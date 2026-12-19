from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import BusinessRuleError
from app.modules.ai_providers import adapters
from app.modules.ai_providers.models import UsageRecord
from app.modules.projects.models import Project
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
        "stakeholder_analyst",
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
    assert run["provider_kind"] == "local_heuristic"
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


def test_quality_and_stakeholder_agents(db_client: TestClient, team: Any, req: Any) -> None:
    _run(db_client, req, "requirement_engineer")
    _run(db_client, req, "quality_checker")
    reports = db_client.get(f"/api/v1/requirements/{req['id']}/quality", headers=BA).json()
    assert len(reports) == 1
    assert reports[0]["overall_score"] < 80  # nothing confirmed yet
    _run(db_client, req, "stakeholder_analyst")
    overview = db_client.get(f"/api/v1/requirements/{req['id']}/stakeholders", headers=BA).json()
    assert overview["assignments"]
    assert all(a["status"] == "suggested" for a in overview["assignments"])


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
        db_client.put(
            "/api/v1/admin/ai/routes/requirement_analysis",
            headers=ADMIN,
            json={"model_pk": model["id"]},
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
    assert providers[0]["kind"] == "local_heuristic"
    routes = db_client.get("/api/v1/admin/ai/routes", headers=ADMIN).json()
    assert len(routes) == 5


class _FakeMessages:
    def __init__(self, response: Any) -> None:
        self.response = response
        self.kwargs: dict[str, Any] = {}

    def create(self, **kwargs: Any) -> Any:
        self.kwargs = kwargs
        return self.response


def _spec(**overrides: Any) -> adapters.CallSpec:
    values: dict[str, Any] = {
        "kind": "anthropic",
        "model_id": "claude-opus-5-5",
        "base_url": None,
        "api_key": "test-key",
        "effort": "medium",
        "max_output_tokens": 16000,
        "inference_geo": None,
        "allow_refusal_fallback": False,
        "timeout_seconds": 5,
    }
    return adapters.CallSpec(**(values | overrides))


def _response(stop: str, text: str = '{"ok": true}') -> Any:
    return SimpleNamespace(
        stop_reason=stop,
        content=[SimpleNamespace(type="text", text=text)],
        usage=SimpleNamespace(input_tokens=120, output_tokens=30),
    )


def test_anthropic_adapter_uses_structured_outputs(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeMessages(_response("end_turn"))
    monkeypatch.setattr(adapters.anthropic, "Anthropic", lambda **_: SimpleNamespace(messages=fake))
    out, inp, outp = adapters.call_model(
        _spec(), system="s", prompt="p", schema={"type": "object"}, heuristic=dict
    )
    assert (out, inp, outp) == ({"ok": True}, 120, 30)
    assert fake.kwargs["output_config"] == {
        "format": {"type": "json_schema", "schema": {"type": "object"}},
        "effort": "medium",
    }
    assert "fallbacks" not in fake.kwargs


def test_anthropic_adapter_refusal(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeMessages(_response("refusal", ""))
    monkeypatch.setattr(adapters.anthropic, "Anthropic", lambda **_: SimpleNamespace(messages=fake))
    with pytest.raises(adapters.ModelRefusedError):
        adapters.call_model(_spec(), system="s", prompt="p", schema={}, heuristic=dict)
    with pytest.raises(BusinessRuleError):
        adapters.call_model(
            _spec(kind="openai_compatible", base_url="http://insecure"),
            system="s",
            prompt="p",
            schema={},
            heuristic=dict,
        )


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
    assert view["run"]["prompt_version"] == "analyst-v3"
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


def test_traceability_counts_sources_and_parent_stories_not_jira_links() -> None:
    from app.modules.agents import heuristics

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

    out = heuristics.quality(
        {
            "read_template": {"mandatory_sections": [], "min_quality_score": 80},
            "read_items": [
                item("US-001", "user_story", 2),
                item("AC-001", "acceptance_criterion", 1, "US-001"),
                item("AC-002", "acceptance_criterion", 1),  # no parent story
                item("BR-01", "business_rule", 0),  # cites nothing
            ],
            "read_trace_links": [],  # no Jira links yet: not held against the spec
        }
    )
    trace = next(d for d in out["dimensions"] if d["name"] == "traceability")
    assert trace["score"] == 50
    assert trace["comment"] == "2/4 items cite their source"
    flagged = {i["item_key"] for i in out["issues"] if i["text"] == "Cites no source or story"}
    assert flagged == {"AC-002", "BR-01"}
