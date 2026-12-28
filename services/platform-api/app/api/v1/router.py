"""Aggregates all version-1 routers. Mounted under /api/v1 by app.main."""

from fastapi import APIRouter

from app.api.v1 import health
from app.modules.agents import api as agents_api
from app.modules.ai_providers import api as ai_providers_api
from app.modules.audit import api as audit_api
from app.modules.code_sources import api as code_sources_api
from app.modules.dashboard import api as dashboard_api
from app.modules.documents import api as documents_api
from app.modules.exports import api as exports_api
from app.modules.identity import api as identity_api
from app.modules.notifications import api as notifications_api
from app.modules.policies import api as policies_api
from app.modules.projects import api as projects_api
from app.modules.requirements import api as requirements_api
from app.modules.stakeholders import api as stakeholders_api
from app.modules.stakeholders import contracts as stakeholders
from app.modules.workflows import api as workflows_api

api_v1_router = APIRouter()
api_v1_router.include_router(health.router)
api_v1_router.include_router(identity_api.router)
api_v1_router.include_router(audit_api.router)
api_v1_router.include_router(projects_api.router)
api_v1_router.include_router(policies_api.router)
api_v1_router.include_router(requirements_api.router)
api_v1_router.include_router(stakeholders_api.router)
api_v1_router.include_router(notifications_api.router)
api_v1_router.include_router(ai_providers_api.router)
api_v1_router.include_router(agents_api.router)
api_v1_router.include_router(documents_api.router)
api_v1_router.include_router(code_sources_api.router)
api_v1_router.include_router(workflows_api.router)
api_v1_router.include_router(dashboard_api.router)
api_v1_router.include_router(exports_api.router)

# Cross-module read hooks (registered here so modules never import each other's internals).
requirements_api.register_counter("open_questions", stakeholders.open_question_counts)
