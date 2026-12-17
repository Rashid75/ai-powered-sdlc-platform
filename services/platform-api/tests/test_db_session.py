"""The request's database work must be committed before the client is told it succeeded."""

from typing import Any

from fastapi import FastAPI, status
from fastapi.testclient import TestClient

from app.shared.db.session import DbSession


class _FailingCommitSession:
    def __init__(self, log: list[str]) -> None:
        self.log = log

    def commit(self) -> None:
        self.log.append("commit")
        raise RuntimeError("commit failed")

    def rollback(self) -> None:
        self.log.append("rollback")

    def close(self) -> None:
        self.log.append("close")


def _app(log: list[str]) -> FastAPI:
    app = FastAPI()
    app.state.session_factory = lambda: _FailingCommitSession(log)

    @app.post("/things", status_code=status.HTTP_201_CREATED)
    def create(session: DbSession) -> dict[str, Any]:
        log.append("endpoint")
        return {"created": True}

    return app


def test_failed_commit_is_never_reported_as_success() -> None:
    log: list[str] = []
    with TestClient(_app(log), raise_server_exceptions=False) as client:
        r = client.post("/things")
    # The commit ran before the response was sent, so its failure becomes the response.
    assert r.status_code == 500
    assert log == ["endpoint", "commit", "rollback", "close"]
