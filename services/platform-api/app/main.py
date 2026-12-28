"""Application entry point.

Run locally:  uv run uvicorn app.main:app --reload --port 8000
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.v1.router import api_v1_router
from app.core.config import Settings, load_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import REQUEST_ID_HEADER, RequestContextMiddleware
from app.shared.db.session import check_database, create_db_engine, make_session_factory

API_V1_PREFIX = "/api/v1"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        yield
        application.state.engine.dispose()

    app = FastAPI(
        lifespan=lifespan,
        title="AI SDLC Platform API",
        version=__version__,
        docs_url="/docs" if settings.docs_enabled else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.docs_enabled else None,
    )
    app.state.settings = settings

    # The engine connects lazily: the app starts even if the database is down, and
    # /health/ready reports it.
    engine = create_db_engine(settings)
    app.state.engine = engine
    app.state.session_factory = make_session_factory(engine)
    app.state.db_check = lambda: check_database(engine)

    register_exception_handlers(app)

    # Middleware added last runs first: CORS wraps the request context.
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            REQUEST_ID_HEADER,
            # Dev sign-in headers are accepted from the browser only in local auth mode.
            *(["X-Dev-User", "X-Dev-MFA"] if settings.auth_mode == "local" else []),
        ],
        expose_headers=[REQUEST_ID_HEADER, "Content-Disposition"],
    )

    app.include_router(api_v1_router, prefix=API_V1_PREFIX)
    return app


app = create_app()
