"""Public interface of the ai_providers module: callers use ``execute`` and nothing else. They
name a task and a step, never a provider or model."""

from app.modules.ai_providers.adapters import ModelRefusedError
from app.modules.ai_providers.service import GenerationResult, execute
from app.modules.ai_providers.tasks import TASKS

__all__ = ["TASKS", "GenerationResult", "ModelRefusedError", "execute"]
