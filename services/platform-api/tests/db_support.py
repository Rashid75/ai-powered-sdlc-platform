"""PostgreSQL test support.

DB tests (marked ``db``) run against the ``sdlc_test`` database from infra/docker-compose.yml:
- once per run: migrate down to base and up to head (proves both directions work);
- per test: everything happens inside a transaction that is rolled back afterwards.
Connection credentials come from services/platform-api/.env (git-ignored).
"""

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine

from app.core.config import Settings
from app.shared.db.session import check_database, create_db_engine

ROOT = Path(__file__).resolve().parent.parent
TEST_DB_NAME = "sdlc_test"


def test_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {"db_name": TEST_DB_NAME, "env": "local"}
    values.update(overrides)
    return Settings(_env_file=ROOT / ".env", **values)  # type: ignore[arg-type]


def alembic_config() -> Config:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    cfg.cmd_opts = None
    cfg.attributes["db_name"] = TEST_DB_NAME
    return cfg


def migrate_test_database() -> None:
    cfg = alembic_config()
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")


def app_engine() -> Engine | None:
    engine = create_db_engine(test_settings())
    return engine if check_database(engine) else None
