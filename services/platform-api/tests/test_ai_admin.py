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
        ({"secret_ref": "OTHER_TOKEN"}, "AI_<NAME>"),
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


def _on(client: TestClient, provider_id: str) -> None:
    r = client.patch(f"{A}/providers/{provider_id}", headers=ADMIN, json={"is_enabled": True})
    assert _approve(client, r.json()["id"]).status_code == 200


def _model(client: TestClient, provider_id: str, name: str = "test-model", **extra: Any) -> Any:
    body = {"provider_id": provider_id, "model_id": name, "display_name": name, **extra}
    r = client.post(f"{A}/models", headers=ADMIN, json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _task(client: TestClient, key: str = "quality_checking") -> dict[str, Any]:
    tasks = client.get(f"{A}/tasks", headers=ADMIN).json()
    return next(t for t in tasks if t["key"] == key)


def _save(client: TestClient, key: str = "quality_checking", **changes: Any) -> Any:
    task = _task(client, key)
    keep = {k: v for k, v in task.items() if k not in ("key", "name", "description", "steps")}
    return client.put(f"{A}/tasks/{key}", headers=ADMIN, json={**keep, **changes})


def test_the_five_tasks_and_what_they_cover(db_client: TestClient, team: Any) -> None:
    tasks = {t["key"]: t for t in db_client.get(f"{A}/tasks", headers=ADMIN).json()}
    assert list(tasks) == [
        "requirement_analysis",
        "requirement_engineering",
        "quality_checking",
        "existing_system_analysis",
        "test_case_generation",
    ]
    assert tasks["quality_checking"]["steps"] == ["Quality check", "Answer check"]
    assert tasks["test_case_generation"]["steps"] == []  # nothing uses it yet
    assert db_client.put(f"{A}/tasks/nope", headers=ADMIN, json={}).status_code == 404


def test_a_task_gets_a_model_and_a_fallback_after_approval(
    db_client: TestClient, team: Any, keyed: None
) -> None:
    before = _task(db_client)["model_pk"]
    p = _provider(db_client)
    m, other = _model(db_client, p["id"]), _model(db_client, p["id"], "other-model")
    off = _save(db_client, model_pk=m["id"])
    assert off.status_code == 409  # the provider is not on yet
    _on(db_client, p["id"])
    same = _save(db_client, model_pk=m["id"], fallback_model_pk=m["id"])
    assert same.status_code == 422

    saved = _save(
        db_client,
        model_pk=m["id"],
        fallback_model_pk=other["id"],
        temperature="0.2",
        timeout_seconds=30,
        retry_count=2,
        max_output_tokens=4000,
    )
    assert saved.status_code == 202, saved.text
    # The limits apply at once; the models wait for a second administrator.
    task = saved.json()["task"]
    assert (task["model_pk"], task["fallback_model_pk"]) == (before, None)
    assert (float(task["temperature"]), task["timeout_seconds"]) == (0.2, 30)
    assert (task["retry_count"], task["max_output_tokens"]) == (2, 4000)
    main, fallback = saved.json()["pending"]
    assert (main["action"], fallback["action"]) == ("route_task", "set_fallback")
    assert "fallback for Quality Checking" in fallback["summary"]
    assert _approve(db_client, main["id"], ADMIN).status_code == 403
    assert _approve(db_client, main["id"]).status_code == 200
    assert _approve(db_client, fallback["id"]).status_code == 200
    task = _task(db_client)
    assert (task["model_pk"], task["fallback_model_pk"]) == (m["id"], other["id"])

    # Saving again without changing the models asks nobody; removing one is immediate.
    assert _save(db_client, retry_count=0).status_code == 200
    assert _save(db_client, fallback_model_pk=None).json()["task"]["fallback_model_pk"] is None
    assert _save(db_client, model_pk=None).json()["task"]["model_pk"] is None


def test_choosing_again_replaces_the_open_request(
    db_client: TestClient, team: Any, keyed: None
) -> None:
    p = _provider(db_client)
    _on(db_client, p["id"])
    m, other = _model(db_client, p["id"]), _model(db_client, p["id"], "other-model")
    [first] = _save(db_client, model_pk=m["id"]).json()["pending"]
    [again] = _save(db_client, model_pk=m["id"]).json()["pending"]
    assert again["id"] == first["id"]
    [second] = _save(db_client, model_pk=other["id"]).json()["pending"]
    assert _approve(db_client, first["id"]).status_code == 409
    assert _approve(db_client, second["id"]).status_code == 200


def test_a_model_must_suit_the_task_and_its_provider(
    db_client: TestClient, team: Any, keyed: None
) -> None:
    p = _provider(db_client)
    _on(db_client, p["id"])
    plain = _model(db_client, p["id"], capabilities=[])
    r = _save(db_client, model_pk=plain["id"])
    assert r.status_code == 422
    assert "structured output" in r.text
    claude = _provider(
        db_client,
        name="Claude (test)",
        kind="anthropic",
        base_url=None,
        secret_ref="AI_CLAUDE",  # noqa: S106 - a name, not a value
    )
    r = db_client.post(
        f"{A}/models",
        headers=ADMIN,
        json={
            "provider_id": claude["id"],
            "model_id": "claude-x",
            "display_name": "Claude X",
            "capabilities": ["structured_output", "temperature"],
        },
    )
    assert r.status_code == 422
    # Only gateways have an address to edit.
    r = db_client.post(f"{A}/providers", headers=ADMIN, json={**GATEWAY, "kind": "openai"})
    assert r.status_code == 422


def test_switching_off_something_in_use_needs_a_confirmation(
    db_client: TestClient, team: Any, keyed: None
) -> None:
    p, model = _routed_model(db_client)
    for url in (f"{A}/providers/{p['id']}", f"{A}/models/{model['id']}"):
        r = db_client.patch(url, headers=ADMIN, json={"is_enabled": False})
        assert r.status_code == 409
        assert r.json()["error"]["details"] == {"tasks": ["Quality Checking"], "can_confirm": True}
        sure = {"is_enabled": False, "confirm_in_use": True}
        r = db_client.patch(url, headers=ADMIN, json=sure)
        assert r.status_code == 200, r.text
        assert r.json()["is_enabled"] is False


def test_connection_test_sends_no_content_and_keeps_the_result(
    db_client: TestClient, team: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    p = _provider(db_client)
    assert (p["tested_at"], p["test_ok"]) == (None, None)
    url = f"{A}/providers/{p['id']}/test"
    assert db_client.post(url, headers=as_user("ba@example.test")).status_code == 403
    r = db_client.post(url, headers=ADMIN).json()  # no key on the server yet
    assert r["test_ok"] is False
    assert "APP_SECRET_HOSTS_AI_GATEWAY_TEST" in r["test_message"]

    monkeypatch.setenv("APP_SECRET_AI_GATEWAY_TEST", "synthetic-test-key")
    monkeypatch.setenv("APP_SECRET_HOSTS_AI_GATEWAY_TEST", "gw.example.test")
    seen: dict[str, Any] = {}

    def get(url: str, **kwargs: Any) -> Any:
        seen.update(kwargs, url=url)
        return adapters.httpx2.Response(200, json={"data": []})

    monkeypatch.setattr(adapters.httpx2, "get", get)
    r = db_client.post(url, headers=ADMIN)
    assert (r.json()["test_ok"], r.json()["test_message"]) == (True, None)
    assert seen["url"] == "https://gw.example.test/v1/models"
    assert seen["follow_redirects"] is False
    assert "synthetic-test-key" not in r.text
    assert r.json()["is_enabled"] is False  # testing does not switch it on

    denied = adapters.httpx2.Response(401, json={"error": {"message": "synthetic-test-key bad"}})
    monkeypatch.setattr(adapters.httpx2, "get", lambda url, **_: denied)
    r = db_client.post(url, headers=ADMIN)
    assert r.json()["test_message"] == "The AI provider rejected the configured credential"


def test_refusal_fallback_needs_approval(db_client: TestClient, team: Any) -> None:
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


def _routed_model(client: TestClient) -> tuple[dict[str, Any], dict[str, Any]]:
    p = _provider(client)
    r = client.patch(f"{A}/providers/{p['id']}", headers=ADMIN, json={"is_enabled": True})
    _approve(client, r.json()["id"])
    model = client.post(
        f"{A}/models",
        headers=ADMIN,
        json={"provider_id": p["id"], "model_id": "test-model", "display_name": "Test model"},
    ).json()
    [request] = _save(client, model_pk=model["id"]).json()["pending"]
    assert _approve(client, request["id"]).status_code == 200
    return p, model


def test_routed_models_and_their_provider_cannot_be_deleted(
    db_client: TestClient, team: Any, keyed: None, db_session: Session
) -> None:
    p, model = _routed_model(db_client)
    r = db_client.delete(f"{A}/models/{model['id']}", headers=ADMIN)
    assert r.status_code == 409
    assert "Quality Checking" in r.text
    r = db_client.delete(f"{A}/providers/{p['id']}", headers=ADMIN)
    assert r.status_code == 409
    assert r.json()["error"]["details"]["can_confirm"] is False

    # Once the task no longer uses it, both can go.
    assert _save(db_client, model_pk=None).status_code == 200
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


def test_delete_needs_mfa(db_client: TestClient, team: Any) -> None:
    p = _provider(db_client)
    no_mfa = as_user("admin@example.test", mfa=False)
    assert db_client.delete(f"{A}/providers/{p['id']}", headers=no_mfa).status_code == 403
