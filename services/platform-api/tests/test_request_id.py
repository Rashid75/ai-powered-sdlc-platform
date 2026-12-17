import json

import pytest
from fastapi.testclient import TestClient

from app.core.middleware import resolve_request_id
from app.main import create_app
from tests.conftest import SettingsFactory


def test_generates_request_id(client: TestClient) -> None:
    response = client.get("/api/v1/health/live")
    request_id = response.headers["X-Request-ID"]
    assert len(request_id) == 32


def test_reuses_well_formed_request_id(client: TestClient) -> None:
    response = client.get("/api/v1/health/live", headers={"X-Request-ID": "abc-12345678"})
    assert response.headers["X-Request-ID"] == "abc-12345678"


@pytest.mark.parametrize("bad", ["short", "has space 123", "x" * 200, "<script>alert</script>"])
def test_replaces_malformed_request_id(bad: str) -> None:
    assert resolve_request_id(bad) != bad


def test_access_log_is_json_without_query_string(
    make_settings: SettingsFactory, capsys: pytest.CaptureFixture[str]
) -> None:
    with TestClient(create_app(make_settings())) as client:
        client.get(
            "/api/v1/health/live?email=someone@example.test",
            headers={"X-Request-ID": "trace-12345678"},
        )

    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.strip()]
    access = [line for line in lines if line.get("logger") == "app.access"]
    assert len(access) == 1
    entry = access[0]
    assert entry["request_id"] == "trace-12345678"
    assert entry["path"] == "/api/v1/health/live"
    assert entry["status"] == 200
    assert "someone@example.test" not in json.dumps(lines)


def _preflight(client: TestClient) -> str:
    r = client.options(
        "/api/v1/me",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "x-dev-user,x-dev-mfa",
        },
    )
    return f"{r.status_code} {r.headers.get('access-control-allow-headers', '')}".lower()


def test_cors_allows_dev_headers_only_in_local_auth_mode(make_settings: SettingsFactory) -> None:
    with TestClient(create_app(make_settings(cors_origins=("http://localhost:5173",)))) as client:
        result = _preflight(client)
    assert result.startswith("200")
    assert "x-dev-user" in result
    oidc = make_settings(
        cors_origins=("http://localhost:5173",),
        auth_mode="oidc",
        oidc_issuer="https://idp.example.test",
        oidc_audience="sdlc",
        oidc_jwks_url="https://idp.example.test/jwks",
    )
    with TestClient(create_app(oidc)) as client:
        assert _preflight(client).startswith("400")
