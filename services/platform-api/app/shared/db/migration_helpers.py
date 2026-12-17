"""Helpers used by Alembic migrations so every module schema is created the same way."""

from alembic import op

APP_GROUP_ROLE = "sdlc_app_rw"


def create_module_schema(schema: str) -> None:
    """Create a module schema and let the runtime role use (not alter) it."""
    op.execute(f'CREATE SCHEMA IF NOT EXISTS "{schema}"')
    op.execute(f'GRANT USAGE ON SCHEMA "{schema}" TO {APP_GROUP_ROLE}')


def drop_module_schema(schema: str) -> None:
    op.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')


def make_append_only(schema: str, table: str) -> None:
    """Rows can be inserted and read, never updated or deleted (enforced by the database)."""
    op.execute(f'REVOKE UPDATE, DELETE, TRUNCATE ON "{schema}"."{table}" FROM {APP_GROUP_ROLE}')
    op.execute(
        f"""
        CREATE OR REPLACE FUNCTION "{schema}".reject_change() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
          RAISE EXCEPTION '%.% is append-only', TG_TABLE_SCHEMA, TG_TABLE_NAME;
        END $$;
        """
    )
    op.execute(
        f"""
        CREATE TRIGGER {table}_append_only
        BEFORE UPDATE OR DELETE ON "{schema}"."{table}"
        FOR EACH ROW EXECUTE FUNCTION "{schema}".reject_change();
        """
    )
