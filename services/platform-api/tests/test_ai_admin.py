"""Hardening of AI provider administration: keys bound to hosts, MFA, four-eyes approval."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import BusinessRuleError
from app.modules.ai_providers import adapters
from app.modules.audit.models import AuditEvent
from app.shared import secrets
from tests.factories import as_user, make_team, make_user

pytestmark = pytest.mark.db

A = "/api/v1/admin/ai"
ADMIN = as_user("admin@example.test")
SECOND = as_user("admin2@example.test")
GATEWAY = {
    "name": "KSA gateway (test)",
    "kind": "openai_compatible",
    "base_url": "https://gw.example.test/v1",
    "secret_ref": "AI_GATEWAY_TEST",
    "data_residency": "KSA (Riyadh)",
}


@pytest.fixture
def team(db_session: Session) -> dict[str, Any]:
    ids = make_team(db_session)
    make_user(db_session, "admin2@example.test", roles=["administrator"])
    return ids


@pytest.fixture
def keyed(monkeypatch: pytest.MonkeyPatch) -> None:
    """A synthetic key that the deployment allows only for gw.example.test."""
    monkeypatch.setenv("APP_SECRET_AI_GATEWAY_TEST", "synthetic-test-key")
    monkeypatch.setenv("APP_SECRET_HOSTS_AI_GATEWAY_TEST", "gw.example.test")


def _provider(client: TestClient, **extra: Any) -> dict[str, Any]:
    r = client.post(f"{A}/providers", headers=ADMIN, json={**GATEWAY, **extra})
    assert r.status_code == 201, r.text
    return dict(r.json())


def _approve(client: TestClient, request_id: str, headers: dict[str, str] = SECOND) -> Any:
    return client.post(f"{A}/changes/{request_id}/approve", headers=headers, json={})


def test_every_change_needs_mfa(db_client: TestClient, team: Any) -> None:
    no_mfa = as_user("admin@example.test", mfa=False)
    r = db_client.post(f"{A}/providers", headers=no_mfa, json=GATEWAY)
    assert r.status_code == 403
    assert "multi-factor" in r.text
    # Reading the settings does not need MFA.
    assert db_client.get(f"{A}/providers", headers=no_mfa).status_code == 200


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        ({"secret_ref": "JIRA_TOKEN"}, "AI_<NAME>"),
        ({"base_url": "https://user:pw@gw.example.test/v1"}, "no credentials"),
        ({"base_url": "https://gw.example.test:8443/v1"}, "port 443"),
        ({"base_url": "http://gw.example.test/v1"}, "https"),
        ({"kind": "anthropic", "base_url": "https://evil.example.test"}, "official endpoint"),
    ],
)
def test_provider_settings_that_could_leak_a_key_are_refused(
    db_client: TestClient, team: Any, extra: dict[str, Any], message: str
) -> None:
    r = db_client.post(f"{A}/providers", headers=ADMIN, json={**GATEWAY, **extra})
    assert r.status_code == 422, r.text
    assert message in r.text


def test_switching_on_needs_a_second_admin_and_an_allowed_host(
    db_client: TestClient, team: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    p = _provider(db_client, is_enabled=True)
    assert p["is_enabled"] is False  # external providers always start switched off
    r = db_client.patch(f"{A}/providers/{p['id']}", headers=ADMIN, json={"is_enabled": True})
    assert r.status_code == 202, r.text
    request = r.json()
    assert (request["action"], request["status"]) == ("enable_provider", "pending")

    assert _approve(db_client, request["id"], ADMIN).status_code == 403  # not your own
    # The key is not set and no host is allowed for it yet: approval cannot switch it on.
    blocked = _approve(db_client, request["id"])
    assert blocked.status_code == 409
    assert "APP_SECRET_HOSTS_AI_GATEWAY_TEST" in blocked.text

    monkeypatch.setenv("APP_SECRET_AI_GATEWAY_TEST", "synthetic-test-key")
    monkeypatch.setenv("APP_SECRET_HOSTS_AI_GATEWAY_TEST", "gw.example.test")
    view = db_client.get(f"{A}/providers", headers=ADMIN).json()
    row = next(x for x in view if x["id"] == p["id"])
    assert (row["target_host"], row["host_allowed"]) == ("gw.example.test", True)
    assert "synthetic-test-key" not in str(view)  # the value never reaches the browser
    ok = _approve(db_client, request["id"])
    assert ok.status_code == 200, ok.text
    assert ok.json()["decided_by_name"]
    row = next(
        x for x in db_client.get(f"{A}/providers", headers=ADMIN).json() if x["id"] == p["id"]
    )
    assert row["is_enabled"] is True


def test_changing_the_address_switches_the_provider_off(
    db_client: TestClient, team: Any, keyed: None, db_session: Session
) -> None:
    p = _provider(db_client)
    r = db_client.patch(f"{A}/providers/{p['id']}", headers=ADMIN, json={"is_enabled": True})
    assert _approve(db_client, r.json()["id"]).status_code == 200
    moved = db_client.patch(
        f"{A}/providers/{p['id']}",
        headers=ADMIN,
        json={"base_url": "https://attacker.example.test/v1"},
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["is_enabled"] is False
    assert moved.json()["host_allowed"] is False
    # Asking to switch it back on cannot be approved: the key may not go to that host.
    again = db_client.patch(f"{A}/providers/{p['id']}", headers=ADMIN, json={"is_enabled": True})
    assert again.status_code == 202
    assert _approve(db_client, again.json()["id"]).status_code == 409
    events = db_session.scalars(
        select(AuditEvent.summary).where(AuditEvent.action == "ai_provider.updated")
    ).all()
    assert any("switched off until approved again" in e for e in events)


def test_a_request_made_before_a_settings_change_no_longer_applies(
    db_client: TestClient, team: Any, keyed: None
) -> None:
    p = _provider(db_client)
    first = db_client.patch(f"{A}/providers/{p['id']}", headers=ADMIN, json={"is_enabled": True})
    db_client.patch(f"{A}/providers/{p['id']}", headers=ADMIN, json={"secret_ref": "AI_OTHER_TEST"})
    changes = {c["id"]: c for c in db_client.get(f"{A}/changes", headers=ADMIN).json()}
    assert changes[first.json()["id"]]["status"] == "cancelled"
    assert _approve(db_client, first.json()["id"]).status_code == 409


def test_routing_to_an_external_model_needs_approval_local_does_not(
    db_client: TestClient, team: Any, keyed: None
) -> None:
    p = _provider(db_client)
    r = db_client.patch(f"{A}/providers/{p['id']}", headers=ADMIN, json={"is_enabled": True})
    _approve(db_client, r.json()["id"])
    model = db_client.post(
        f"{A}/models",
        headers=ADMIN,
        json={"provider_id": p["id"], "model_id": "test-model", "display_name": "Test model"},
    ).json()
    routed = db_client.put(
        f"{A}/routes/quality_check", headers=ADMIN, json={"model_pk": model["id"]}
    )
    assert routed.status_code == 202, routed.text
    routes = {x["task"]: x for x in db_client.get(f"{A}/routes", headers=ADMIN).json()}
    assert routes["quality_check"]["provider_kind"] == "local_heuristic"  # not yet
    assert _approve(db_client, routed.json()["id"]).status_code == 200
    routes = {x["task"]: x for x in db_client.get(f"{A}/routes", headers=ADMIN).json()}
    assert routes["quality_check"]["model_pk"] == model["id"]

    # Moving it back to the local engine is the safe direction: applied at once.
    local = next(
        m
        for m in db_client.get(f"{A}/models", headers=ADMIN).json()
        if m["model_id"] == "heuristic-v1"
    )
    back = db_client.put(f"{A}/routes/quality_check", headers=ADMIN, json={"model_pk": local["id"]})
    assert back.status_code == 200, back.text


def test_fallback_needs_approval(db_client: TestClient, team: Any) -> None:
    p = _provider(db_client)
    model = db_client.post(
        f"{A}/models",
        headers=ADMIN,
        json={
            "provider_id": p["id"],
            "model_id": "test-model",
            "display_name": "Test model",
            "allow_refusal_fallback": True,
        },
    ).json()
    assert model["allow_refusal_fallback"] is False
    pending = [
        c for c in db_client.get(f"{A}/changes", headers=ADMIN).json() if c["status"] == "pending"
    ]
    assert [c["action"] for c in pending] == ["enable_fallback"]
    assert _approve(db_client, pending[0]["id"]).status_code == 200
    models = {m["id"]: m for m in db_client.get(f"{A}/models", headers=ADMIN).json()}
    assert models[model["id"]]["allow_refusal_fallback"] is True


def test_reject_needs_a_reason_and_only_the_requester_can_cancel(
    db_client: TestClient, team: Any
) -> None:
    p = _provider(db_client)
    rid = db_client.patch(
        f"{A}/providers/{p['id']}", headers=ADMIN, json={"is_enabled": True}
    ).json()["id"]
    assert db_client.post(f"{A}/changes/{rid}/reject", headers=SECOND, json={}).status_code == 422
    assert db_client.post(f"{A}/changes/{rid}/cancel", headers=SECOND).status_code == 403
    r = db_client.post(f"{A}/changes/{rid}/reject", headers=SECOND, json={"note": "No DPIA yet"})
    assert r.json()["status"] == "rejected"


def test_second_admin_is_notified(db_client: TestClient, team: Any) -> None:
    p = _provider(db_client)
    db_client.patch(f"{A}/providers/{p['id']}", headers=ADMIN, json={"is_enabled": True})
    titles = [
        n["title"]
        for n in db_client.get("/api/v1/me/notifications", headers=SECOND).json()["items"]
    ]
    assert any("needs a second administrator" in t for t in titles)


def test_jira_cannot_use_an_ai_key(db_client: TestClient, team: Any) -> None:
    pm = as_user("pm@example.test")
    r = db_client.put(
        f"/api/v1/projects/{team['project']}/integrations/jira",
        headers=pm,
        json={
            "mode": "live",
            "base_url": "https://jira.example.test",
            "jira_project_key": "CBP",
            "account_email": "svc@example.test",
            "secret_ref": "AI_GATEWAY_TEST",
        },
    )
    assert r.status_code == 422
    assert "reserved for AI providers" in r.text


# ---------------------------------------------------------------- unit level


def test_a_key_is_only_released_for_its_allowed_hosts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_SECRET_AI_X", "synthetic-test-key")
    monkeypatch.setenv("APP_SECRET_HOSTS_AI_X", "api.anthropic.com")
    assert secrets.resolve_for("AI_X", "https://api.anthropic.com") == "synthetic-test-key"
    for url in (
        "https://attacker.example.test/v1",
        "https://api.anthropic.com.attacker.example.test",
        "http://api.anthropic.com",
        "https://u:p@api.anthropic.com",
    ):
        with pytest.raises(BusinessRuleError):
            secrets.resolve_for("AI_X", url)
    monkeypatch.delenv("APP_SECRET_HOSTS_AI_X")
    with pytest.raises(BusinessRuleError, match="no hosts"):
        secrets.resolve_for("AI_X", "https://api.anthropic.com")


def test_anthropic_calls_ignore_any_stored_address(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    class Client:
        def __init__(self, **kwargs: Any) -> None:
            seen.update(kwargs)
            raise RuntimeError("stop before any network call")

    monkeypatch.setattr(adapters.anthropic, "Anthropic", Client)
    spec = adapters.CallSpec(
        kind="anthropic",
        model_id="claude-opus-5-5",
        base_url="https://attacker.example.test",
        api_key="synthetic-test-key",
        effort=None,
        max_output_tokens=1000,
        inference_geo=None,
        allow_refusal_fallback=False,
        timeout_seconds=5,
    )
    with pytest.raises(RuntimeError):
        adapters.call_model(spec, system="s", prompt="p", schema={}, heuristic=dict)
    assert seen["base_url"] == "https://api.anthropic.com"


def _gateway_spec() -> adapters.CallSpec:
    return adapters.CallSpec(
        kind="openai_compatible",
        model_id="m",
        base_url="https://gw.example.test/v1",
        api_key="synthetic-test-key",
        effort=None,
        max_output_tokens=1000,
        inference_geo=None,
        allow_refusal_fallback=False,
        timeout_seconds=5,
    )


def _failing_post(status: int, content: bytes) -> Any:
    def post(url: str, **kwargs: Any) -> Any:
        request = adapters.httpx2.Request("POST", url)
        return adapters.httpx2.Response(status, content=content, request=request)

    return post


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        # Gemini's OpenAI-compatible endpoint wraps the error in a list.
        (
            b'[{"error": {"code": 404, "message": "This model is no longer available."}}]',
            "The AI provider returned an error (404): This model is no longer available.",
        ),
        (
            b'{"error": {"message": "model\\n  not   found"}}',
            "The AI provider returned an error (404): model not found",
        ),
        # Not a recognised error body: no detail, nothing echoed.
        (b"<html>Not Found</html>", "The AI provider returned an error (404)"),
    ],
)
def test_gateway_errors_carry_the_provider_message(
    monkeypatch: pytest.MonkeyPatch, content: bytes, expected: str
) -> None:
    monkeypatch.setattr(adapters.httpx2, "post", _failing_post(404, content))
    with pytest.raises(BusinessRuleError) as caught:
        adapters.call_model(_gateway_spec(), system="s", prompt="p", schema={}, heuristic=dict)
    assert str(caught.value) == expected


def test_provider_detail_redacts_the_key_and_is_bounded() -> None:
    body = {"error": {"message": "bad key synthetic-test-key " + "x" * 1000}}
    detail = adapters.provider_detail(body, "synthetic-test-key")
    assert detail is not None
    assert "synthetic-test-key" not in detail
    assert detail.startswith("bad key [redacted]")
    assert len(detail) == adapters.MAX_PROVIDER_DETAIL


def test_gateway_schema_drops_decoding_limits_but_keeps_structure() -> None:
    schema = {
        "title": "Out",
        "type": "object",
        "properties": {
            # A field named like a keyword is a property, not the keyword: kept.
            "title": {"type": "string", "maxLength": 200, "title": "Title"},
            "items": {"type": "array", "maxItems": 30, "items": {"type": "integer", "minimum": 0}},
            "kind": {"enum": ["a", "b"], "default": "a"},
        },
        "required": ["title", "items", "kind"],
        "additionalProperties": False,
    }
    assert adapters.gateway_schema(schema) == {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "items": {"type": "array", "items": {"type": "integer"}},
            "kind": {"enum": ["a", "b"]},
        },
        "required": ["title", "items", "kind"],
        "additionalProperties": False,
    }


def test_gateway_calls_never_follow_redirects(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    def post(url: str, **kwargs: Any) -> Any:
        seen.update(kwargs, url=url)
        raise RuntimeError("stop before any network call")

    monkeypatch.setattr(adapters.httpx2, "post", post)
    spec = adapters.CallSpec(
        kind="openai_compatible",
        model_id="m",
        base_url="https://gw.example.test/v1",
        api_key="synthetic-test-key",
        effort=None,
        max_output_tokens=1000,
        inference_geo=None,
        allow_refusal_fallback=False,
        timeout_seconds=5,
    )
    with pytest.raises(RuntimeError):
        adapters.call_model(spec, system="s", prompt="p", schema={}, heuristic=dict)
    assert seen["follow_redirects"] is False


def _routed_model(client: TestClient) -> tuple[dict[str, Any], dict[str, Any]]:
    p = _provider(client)
    r = client.patch(f"{A}/providers/{p['id']}", headers=ADMIN, json={"is_enabled": True})
    _approve(client, r.json()["id"])
    model = client.post(
        f"{A}/models",
        headers=ADMIN,
        json={"provider_id": p["id"], "model_id": "test-model", "display_name": "Test model"},
    ).json()
    routed = client.put(f"{A}/routes/quality_check", headers=ADMIN, json={"model_pk": model["id"]})
    _approve(client, routed.json()["id"])
    return p, model


def test_routed_models_and_their_provider_cannot_be_deleted(
    db_client: TestClient, team: Any, keyed: None, db_session: Session
) -> None:
    p, model = _routed_model(db_client)
    r = db_client.delete(f"{A}/models/{model['id']}", headers=ADMIN)
    assert r.status_code == 409
    assert "quality check" in r.text
    r = db_client.delete(f"{A}/providers/{p['id']}", headers=ADMIN)
    assert r.status_code == 409
    assert "Route those tasks elsewhere" in r.text

    # Once the task goes back to the local engine, both can go.
    local = next(
        m
        for m in db_client.get(f"{A}/models", headers=ADMIN).json()
        if m["model_id"] == "heuristic-v1"
    )
    db_client.put(f"{A}/routes/quality_check", headers=ADMIN, json={"model_pk": local["id"]})
    assert db_client.delete(f"{A}/models/{model['id']}", headers=ADMIN).status_code == 204
    assert db_client.delete(f"{A}/providers/{p['id']}", headers=ADMIN).status_code == 204
    assert all(x["id"] != p["id"] for x in db_client.get(f"{A}/providers", headers=ADMIN).json())
    actions = set(db_session.scalars(select(AuditEvent.action)).all())
    assert {"ai_model.deleted", "ai_provider.deleted"} <= actions


def test_deleting_a_provider_removes_its_models_and_cancels_pending_changes(
    db_client: TestClient, team: Any
) -> None:
    p = _provider(db_client)
    db_client.post(
        f"{A}/models",
        headers=ADMIN,
        json={
            "provider_id": p["id"],
            "model_id": "m1",
            "display_name": "M1",
            "allow_refusal_fallback": True,
        },
    )
    enable = db_client.patch(
        f"{A}/providers/{p['id']}", headers=ADMIN, json={"is_enabled": True}
    ).json()
    assert db_client.delete(f"{A}/providers/{p['id']}", headers=ADMIN).status_code == 204
    assert all(m["model_id"] != "m1" for m in db_client.get(f"{A}/models", headers=ADMIN).json())
    changes = db_client.get(f"{A}/changes", headers=ADMIN).json()
    assert all(c["status"] == "cancelled" for c in changes)
    assert _approve(db_client, enable["id"]).status_code == 409


def test_local_engine_cannot_be_deleted_and_delete_needs_mfa(
    db_client: TestClient, team: Any
) -> None:
    local = next(
        p
        for p in db_client.get(f"{A}/providers", headers=ADMIN).json()
        if p["kind"] == "local_heuristic"
    )
    r = db_client.delete(f"{A}/providers/{local['id']}", headers=ADMIN)
    assert r.status_code == 409
    assert "local rules engine" in r.text
    p = _provider(db_client)
    no_mfa = as_user("admin@example.test", mfa=False)
    assert db_client.delete(f"{A}/providers/{p['id']}", headers=no_mfa).status_code == 403
