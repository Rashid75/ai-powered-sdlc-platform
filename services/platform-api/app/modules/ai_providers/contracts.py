"""Public interface of the ai_providers module: agents call ``generate`` and nothing else."""

from app.modules.ai_providers.adapters import ModelRefusedError
from app.modules.ai_providers.service import TASKS, GenerationResult, generate

__all__ = ["TASKS", "GenerationResult", "ModelRefusedError", "generate"]
