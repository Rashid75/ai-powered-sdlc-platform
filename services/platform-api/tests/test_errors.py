from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.errors import NotFoundError
from app.main import create_app
from tests.conftest import SettingsFactory

LEAK_MARKER = "do-not-leak-4f2a"


@pytest.fixture
def error_client(make_settings: SettingsFactory) -> Iterator[TestClient]:
    app: FastAPI = create_app(make_settings())

    @app.get("/test/not-found")
    def not_found() -> None:
        raise NotFoundError("Requirement not found", details={"key": "REQ-999"})

    @app.get("/test/crash")
    def crash() -> None:
        raise RuntimeError(f"internal detail {LEAK_MARKER}")

    @app.get("/test/items/{item_id}")
    def item(item_id: int) -> dict[str, int]:
        return {"item_id": item_id}

    with TestClient(app) as client:
        yield client


def _assert_envelope(body: dict[str, object], code: str) -> dict[str, object]:
    assert set(body) == {"error"}
    error = body["error"]
    assert isinstance(error, dict)
    assert set(error) == {"code", "message", "details", "request_id"}
    assert error["code"] == code
    assert isinstance(error["request_id"], str)
    return error


def test_app_error_uses_envelope(error_client: TestClient) -> None:
    response = error_client.get("/test/not-found")
    assert response.status_code == 404
    error = _assert_envelope(response.json(), "not_found")
    assert error["message"] == "Requirement not found"
    assert error["details"] == {"key": "REQ-999"}


def test_unknown_route_uses_envelope(error_client: TestClient) -> None:
    response = error_client.get("/api/v1/nope")
    assert response.status_code == 404
    _assert_envelope(response.json(), "not_found")


def test_method_not_allowed_uses_envelope(error_client: TestClient) -> None:
    response = error_client.post("/api/v1/health/live")
    assert response.status_code == 405
    _assert_envelope(response.json(), "method_not_allowed")


def test_validation_error_omits_input_values(error_client: TestClient) -> None:
    response = error_client.get(f"/test/items/{LEAK_MARKER}")
    assert response.status_code == 422
    error = _assert_envelope(response.json(), "validation_error")
    assert isinstance(error["details"], list)
    assert error["details"][0]["loc"] == ["path", "item_id"]
    assert LEAK_MARKER not in response.text


def test_unhandled_error_hides_internals(error_client: TestClient) -> None:
    response = error_client.get("/test/crash")
    assert response.status_code == 500
    error = _assert_envelope(response.json(), "internal_error")
    assert error["message"] == "An unexpected error occurred"
    assert LEAK_MARKER not in response.text
    assert "Traceback" not in response.text
    assert response.headers["X-Request-ID"] == error["request_id"]
