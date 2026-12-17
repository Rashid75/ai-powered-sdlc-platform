"""Imports every module's models so Base.metadata is complete (Alembic, tests)."""

import importlib
import pkgutil

import app.modules


def import_all_models() -> None:
    for module in pkgutil.iter_modules(app.modules.__path__):
        if module.ispkg:
            try:
                importlib.import_module(f"app.modules.{module.name}.models")
            except ModuleNotFoundError as exc:
                if exc.name != f"app.modules.{module.name}.models":
                    raise
