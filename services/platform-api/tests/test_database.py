"""Database foundation: migrations, least-privilege roles, session handling."""

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from fastapi.testclient import TestClient
from sqlalchemy import Engine, inspect, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.shared.db.base import Base
from app.shared.db.registry import import_all_models
from app.shared.db.session import create_db_engine
from tests import db_support

pytestmark = pytest.mark.db


def test_migrations_are_at_head(db_engine: Engine) -> None:
    from alembic.script import ScriptDirectory

    head = ScriptDirectory.from_config(db_support.alembic_config()).get_current_head()
    migrator = create_db_engine(db_support.test_settings(), migration=True)
    with migrator.connect() as conn:
        version = conn.execute(text("SELECT version_num FROM platform_meta.alembic_version"))
        assert version.scalar_one() == head
    migrator.dispose()


def test_models_match_migrations(db_engine: Engine) -> None:
    """Every model change must ship with a migration (no pending differences)."""
    import_all_models()
    migrator = create_db_engine(db_support.test_settings(), migration=True)
    with migrator.connect() as conn:
        ctx = MigrationContext.configure(
            conn,
            opts={
                "include_schemas": True,
                "compare_type": True,
                "version_table_schema": "platform_meta",
                "include_name": _include_name,
            },
        )
        diff = compare_metadata(ctx, Base.metadata)
    migrator.dispose()
    assert diff == []


def _include_name(name: str | None, type_: str, parent_names: object) -> bool:
    if type_ == "schema":
        return name not in {"public", "platform_meta", None}
    return True


def test_runtime_role_cannot_change_schema(db_session: Session) -> None:
    with pytest.raises(ProgrammingError):
        db_session.execute(text("CREATE TABLE platform_meta.forbidden (i int)"))


def test_runtime_role_is_not_migrator(db_session: Session) -> None:
    assert db_session.execute(text("SELECT current_user")).scalar_one() == "sdlc_app"


def test_migration_downgrade_and_upgrade_roundtrip(db_engine: Engine) -> None:
    cfg = db_support.alembic_config()
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    assert "platform_meta" in inspect(db_engine).get_schema_names()


def test_ready_reports_real_database(db_engine: Engine) -> None:
    from app.main import create_app

    with TestClient(create_app(db_support.test_settings())) as client:
        response = client.get("/api/v1/health/ready")
    assert response.status_code == 200
    assert response.json()["checks"] == {"database": "ok"}
