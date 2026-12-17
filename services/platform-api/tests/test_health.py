from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import __version__


def test_live(client: TestClient) -> None:
    response = client.get("/api/v1/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_when_database_answers(app: FastAPI, client: TestClient) -> None:
    app.state.db_check = lambda: True
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "checks": {"database": "ok"}}


def test_ready_degraded_when_database_down(app: FastAPI, client: TestClient) -> None:
    app.state.db_check = lambda: False
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "degraded", "checks": {"database": "failed"}}


def test_live_does_not_depend_on_database(app: FastAPI, client: TestClient) -> None:
    app.state.db_check = lambda: False
    assert client.get("/api/v1/health/live").status_code == 200


def test_meta_exposes_identity_only(client: TestClient) -> None:
    response = client.get("/api/v1/meta")
    assert response.status_code == 200
    assert response.json() == {
        "service": "platform-api",
        "version": __version__,
        "environment": "local",
        "api_version": "v1",
    }


def test_unversioned_path_is_not_served(client: TestClient) -> None:
    assert client.get("/health/live").status_code == 404
