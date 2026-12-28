"""Shared fixtures. Tests never read a developer's .env file or APP_* variables."""

import os
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, update
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.main import create_app
from app.modules.policies.models import Template
from tests import db_support, fake_ai


@pytest.fixture(autouse=True)
def _isolate_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in list(os.environ):
        if key.startswith("APP_"):
            monkeypatch.delenv(key)
    # Never read a developer's real keys from .env during tests.
    monkeypatch.setenv("APP_SECRETS_FROM_DOTENV", "false")


SettingsFactory = Callable[..., Settings]


@pytest.fixture
def make_settings() -> SettingsFactory:
    def factory(**overrides: Any) -> Settings:
        return Settings(_env_file=None, **overrides)

    return factory


@pytest.fixture
def app(make_settings: SettingsFactory) -> FastAPI:
    return create_app(make_settings())


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


# ---------------------------------------------------------------- database fixtures


@pytest.fixture(scope="session")
def db_engine() -> Iterator[Engine]:
    engine = db_support.app_engine()
    if engine is None:
        pytest.skip("PostgreSQL test database not reachable (cd infra; docker compose up -d db)")
    db_support.migrate_test_database()
    yield engine
    engine.dispose()


@pytest.fixture
def db_session(db_engine: Engine, monkeypatch: pytest.MonkeyPatch) -> Iterator[Session]:
    """A session whose work is always rolled back, even if the code under test commits. Every AI
    task has a stand-in model (tests/fake_ai.py)."""
    connection = db_engine.connect()
    outer = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    fake_ai.install(session, monkeypatch)
    # Retired for users (migration 0035), but its three sign-offs are what the workflow tests need.
    session.execute(
        update(Template)
        .where(Template.code == "payment_workflow", Template.version == 2)
        .values(is_active=True)
    )
    try:
        yield session
    finally:
        session.close()
        outer.rollback()
        connection.close()


@pytest.fixture
def db_app(db_session: Session) -> FastAPI:
    """The full app wired to the rolled-back test session."""
    application = create_app(db_support.test_settings())
    application.state.session_factory = lambda: _NonClosingSession(db_session)
    application.state.db_check = lambda: True
    return application


@pytest.fixture
def db_client(db_app: FastAPI) -> Iterator[TestClient]:
    with TestClient(db_app) as test_client:
        yield test_client


class _NonClosingSession:
    """Per-request proxy: each request runs in its own SAVEPOINT, so a failed request rolls back
    only its own work (like production), never the test's setup data."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._nested = session.begin_nested()

    def __getattr__(self, name: str) -> Any:
        return getattr(self._session, name)

    def commit(self) -> None:
        if self._nested.is_active:
            self._nested.commit()

    def close(self) -> None:
        if self._nested.is_active:
            self._nested.rollback()

    def rollback(self) -> None:
        if self._nested.is_active:
            self._nested.rollback()


__all__ = ["SettingsFactory", "sessionmaker"]
