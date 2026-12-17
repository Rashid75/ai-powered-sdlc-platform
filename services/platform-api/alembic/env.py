"""Alembic environment: migrations run with the schema-owner (migration) login."""

from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import text

from app.core.config import Settings
from app.shared.db.base import Base
from app.shared.db.registry import import_all_models
from app.shared.db.session import create_db_engine

VERSION_SCHEMA = "platform_meta"

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

import_all_models()
target_metadata = Base.metadata


def _settings() -> Settings:
    overrides: dict[str, str] = {}
    db_name = context.get_x_argument(as_dictionary=True).get("db_name") or config.attributes.get(
        "db_name"
    )
    if db_name:
        overrides["db_name"] = db_name
    env_file = Path(__file__).resolve().parent.parent / ".env"
    return Settings(_env_file=env_file, **overrides)  # type: ignore[arg-type]


def _include_object(
    obj: object, name: str | None, type_: str, reflected: bool, compare_to: object
) -> bool:
    """With ``-x schemas=a,b`` autogenerate only looks at those module schemas, so each module's
    change can be generated as its own migration."""
    only = context.get_x_argument(as_dictionary=True).get("schemas")
    if not only or type_ != "table":
        return True
    schema = getattr(obj, "schema", None)
    return schema in set(only.split(","))


def run_migrations_offline() -> None:
    raise SystemExit("Offline (SQL script) migrations are not used; run against a database.")


def run_migrations_online() -> None:
    engine = create_db_engine(_settings(), migration=True)
    with engine.connect() as connection:
        connection.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{VERSION_SCHEMA}"'))
        connection.commit()
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            version_table_schema=VERSION_SCHEMA,
            include_schemas=True,
            compare_type=True,
            include_object=_include_object,
        )
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
