"""Engine and per-request session management (SQLAlchemy 2.x, psycopg 3, synchronous)."""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import URL
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings


def build_url(settings: Settings, *, migration: bool = False) -> URL:
    user = settings.db_migration_user if migration else settings.db_user
    password = settings.db_migration_password if migration else settings.db_password
    return URL.create(
        "postgresql+psycopg",
        username=user,
        password=password.get_secret_value(),
        host=settings.db_host,
        port=settings.db_port,
        database=settings.db_name,
    )


def create_db_engine(settings: Settings, *, migration: bool = False) -> Engine:
    return create_engine(
        build_url(settings, migration=migration),
        pool_pre_ping=True,
        # Never put bound parameters (which can hold personal data) in errors or logs.
        hide_parameters=True,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_pool_size,
        connect_args={
            "connect_timeout": settings.db_connect_timeout_seconds,
            "application_name": settings.service_name,
            # Fail fast instead of hanging a request on a stuck query.
            "options": f"-c statement_timeout={settings.db_statement_timeout_ms}",
        },
    )


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def check_database(engine: Engine) -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:  # any driver/network error means "not ready"
        return False


def get_db_session(request: Request) -> Iterator[Session]:
    """One session per request: committed on success, rolled back on any error."""
    factory: sessionmaker[Session] = request.app.state.session_factory
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


# scope="function": commit (or roll back) as soon as the endpoint returns, *before* the response
# is sent. With the default request scope FastAPI runs this cleanup after sending the response,
# so a client could be told "created" for a write that then failed to commit, or read stale data.
DbSession = Annotated[Session, Depends(get_db_session, scope="function")]
