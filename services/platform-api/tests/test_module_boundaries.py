"""Enforces the module boundary rules from docs/architecture/service-boundaries.md.

1. A module may import another module only through its ``contracts`` module.
2. ``app.core`` and ``app.shared`` must not import business modules or the API layer.
3. ``app.api`` may import a module's ``api`` (router) or ``contracts`` only.
"""

import ast
from importlib.util import resolve_name
from pathlib import Path

import pytest

APP_DIR = Path(__file__).resolve().parent.parent / "app"


def _module_name(path: Path, root: Path) -> str:
    parts = list(path.relative_to(root.parent).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _imported_names(source: str, module: str, is_package: bool) -> list[str]:
    package = module if is_package else module.rpartition(".")[0]
    names: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                base = resolve_name("." * node.level + base, package)
            names.extend(f"{base}.{alias.name}" for alias in node.names)
    return names


def find_violations(files: dict[str, tuple[str, bool]]) -> list[str]:
    """``files`` maps module name -> (source, is_package). Returns readable violations."""
    violations: list[str] = []
    for module, (source, is_package) in files.items():
        owner = module.split(".")
        for target in _imported_names(source, module, is_package):
            parts = target.split(".")
            if parts[0] != "app":
                continue
            targets_module = parts[:2] == ["app", "modules"] and len(parts) >= 3
            layer = owner[1] if len(owner) > 1 else ""

            if layer in {"core", "shared"}:
                if targets_module or parts[:2] == ["app", "api"]:
                    violations.append(f"{module} -> {target}: core/shared must stay technical")
            elif layer == "api":
                if targets_module and (len(parts) < 4 or parts[3] not in {"api", "contracts"}):
                    violations.append(f"{module} -> {target}: api may use module api/contracts")
            elif layer == "modules" and len(owner) >= 3 and targets_module:
                same_module = parts[2] == owner[2]
                via_contracts = len(parts) >= 4 and parts[3] == "contracts"
                if not same_module and not via_contracts:
                    violations.append(f"{module} -> {target}: use {'.'.join(parts[:3])}.contracts")
    return violations


def _load_app_sources() -> dict[str, tuple[str, bool]]:
    return {
        _module_name(path, APP_DIR): (path.read_text(encoding="utf-8"), path.name == "__init__.py")
        for path in APP_DIR.rglob("*.py")
    }


def test_application_respects_module_boundaries() -> None:
    sources = _load_app_sources()
    assert "app.main" in sources  # sanity: the scan found the code
    assert find_violations(sources) == []


@pytest.mark.parametrize(
    ("module", "source"),
    [
        ("app.modules.projects.service", "from app.modules.requirements.service import x"),
        ("app.modules.projects.service", "from app.modules.requirements import models"),
        ("app.modules.projects.service", "import app.modules.requirements.repository"),
        ("app.modules.projects.service", "from app.modules import requirements"),
        ("app.modules.projects.service", "from ..requirements.models import Requirement"),
        ("app.core.config", "from app.modules.projects.contracts import get_project"),
        ("app.shared.actor", "from app.api.v1 import router"),
        ("app.api.v1.router", "from app.modules.projects.service import ProjectService"),
    ],
)
def test_detects_forbidden_imports(module: str, source: str) -> None:
    assert find_violations({module: (source, False)}) != []


@pytest.mark.parametrize(
    ("module", "source"),
    [
        ("app.modules.projects.service", "from app.modules.requirements.contracts import f"),
        ("app.modules.projects.service", "from app.modules.requirements import contracts"),
        ("app.modules.projects.service", "from app.modules.projects.models import Project"),
        ("app.modules.projects.service", "from .repository import ProjectRepository"),
        ("app.modules.projects.service", "from app.shared.actor import Actor"),
        ("app.api.v1.router", "from app.modules.projects import api"),
        ("app.core.config", "from pydantic import BaseModel"),
    ],
)
def test_allows_permitted_imports(module: str, source: str) -> None:
    assert find_violations({module: (source, False)}) == []
