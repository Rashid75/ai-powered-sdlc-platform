"""Health and service metadata endpoints (no authentication, no sensitive data)."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel

from app import __version__
from app.core.config import Environment, Settings, get_settings

router = APIRouter(tags=["health"])


class LiveResponse(BaseModel):
    status: Literal["ok"] = "ok"


class ReadyResponse(BaseModel):
    status: Literal["ok", "degraded"]
    checks: dict[str, Literal["ok", "failed"]]


class MetaResponse(BaseModel):
    service: str
    version: str
    environment: Environment
    api_version: Literal["v1"] = "v1"


@router.get("/health/live")
def live() -> LiveResponse:
    """The process is running."""
    return LiveResponse()


@router.get("/health/ready")
def ready(request: Request, response: Response) -> ReadyResponse:
    """The service can take traffic: all dependencies answer. 503 when degraded."""
    checks: dict[str, Literal["ok", "failed"]] = {
        "database": "ok" if request.app.state.db_check() else "failed",
    }
    healthy = all(v == "ok" for v in checks.values())
    if not healthy:
        response.status_code = 503
    return ReadyResponse(status="ok" if healthy else "degraded", checks=checks)


@router.get("/meta")
def meta(settings: Annotated[Settings, Depends(get_settings)]) -> MetaResponse:
    """Service identity. Never includes hostnames, secrets or configuration values."""
    return MetaResponse(
        service=settings.service_name, version=__version__, environment=settings.env
    )
