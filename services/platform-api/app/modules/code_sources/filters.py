"""Which files of a repository are analysed. Repository content is untrusted: paths are
validated, secret files are never read, and only known source and config types are kept."""

import posixpath
import re
from dataclasses import dataclass

MAX_PATH_CHARS = 400
MAX_DEPTH = 30

# Folders that hold dependencies, build output, tool caches or version-control data.
EXCLUDED_DIRS = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        "node_modules",
        "bower_components",
        "vendor",
        "dist",
        "build",
        "out",
        "target",
        "bin",
        "obj",
        ".venv",
        "venv",
        "env",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".tox",
        ".gradle",
        ".idea",
        ".vscode",
        ".next",
        ".nuxt",
        ".angular",
        ".terraform",
        "coverage",
        ".cache",
    }
)

# Files that typically hold credentials: never uploaded or stored, whatever their content.
_BLOCKED_NAMES = frozenset(
    {
        "credentials.json",
        "credentials.yml",
        "credentials.yaml",
        ".npmrc",
        ".pypirc",
        ".netrc",
        ".htpasswd",
        ".pgpass",
        ".git-credentials",
        ".dockercfg",
        "kubeconfig",
        "id_rsa",
        "id_dsa",
        "id_ecdsa",
        "id_ed25519",
    }
)
_BLOCKED_SUFFIXES = (
    ".pem",
    ".key",
    ".p12",
    ".pfx",
    ".jks",
    ".keystore",
    ".kdbx",
    ".tfstate",
    ".tfvars",
    ".ppk",
    ".asc",
    ".gpg",
)
_BLOCKED_PATTERNS = (
    re.compile(r"^\.env(\..*)?$"),  # .env, .env.local, .env.production ...
    re.compile(r"^secrets?\..*$"),
    re.compile(r"^id_(rsa|dsa|ecdsa|ed25519)(\..*)?$"),
    re.compile(r"^service[-_]?account.*\.json$"),
    re.compile(r".*\.tfstate\..*$"),
)

# Generated or third-party files that add size, not understanding.
_NOISE_NAMES = frozenset(
    {
        "package-lock.json",
        "yarn.lock",
        "pnpm-lock.yaml",
        "poetry.lock",
        "uv.lock",
        "pipfile.lock",
        "composer.lock",
        "gemfile.lock",
        "cargo.lock",
        "go.sum",
    }
)
_NOISE_SUFFIXES = (".min.js", ".min.css", ".map", ".snap")

# Source code and the configuration around it, by extension -> language label.
LANGUAGES: dict[str, str] = {
    ".py": "Python",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".java": "Java",
    ".kt": "Kotlin",
    ".kts": "Kotlin",
    ".scala": "Scala",
    ".cs": "C#",
    ".go": "Go",
    ".rb": "Ruby",
    ".php": "PHP",
    ".rs": "Rust",
    ".swift": "Swift",
    ".c": "C",
    ".h": "C",
    ".cpp": "C++",
    ".hpp": "C++",
    ".sql": "SQL",
    ".graphql": "GraphQL",
    ".proto": "Protobuf",
    ".yaml": "YAML",
    ".yml": "YAML",
    ".json": "JSON",
    ".xml": "XML",
    ".toml": "TOML",
    ".ini": "Config",
    ".cfg": "Config",
    ".conf": "Config",
    ".properties": "Config",
    ".gradle": "Gradle",
    ".csproj": "XML",
    ".prisma": "Prisma",
    ".tf": "Terraform",
    ".md": "Markdown",
    ".txt": "Text",
    ".html": "HTML",
    ".css": "CSS",
    ".scss": "CSS",
    ".vue": "Vue",
    ".svelte": "Svelte",
    ".sh": "Shell",
    ".ps1": "PowerShell",
}
_NAMED_FILES = {
    "dockerfile": "Docker",
    "makefile": "Make",
    "jenkinsfile": "Groovy",
    "go.mod": "Go module",
}


@dataclass(frozen=True)
class Verdict:
    keep: bool
    reason: str  # "kept" or why it was left out
    language: str = ""


def normalise_path(raw: str) -> str | None:
    """A safe relative POSIX path, or None if the path is unusable (absolute, climbing out with
    '..', drive letters, control characters, too long or too deep)."""
    if not raw or len(raw) > MAX_PATH_CHARS or any(ord(c) < 32 for c in raw):
        return None
    path = raw.replace("\\", "/")
    if path.startswith("/") or re.match(r"^[A-Za-z]:", path):
        return None
    parts = [p for p in path.split("/") if p not in ("", ".")]
    if not parts or any(p == ".." for p in parts) or len(parts) > MAX_DEPTH:
        return None
    return posixpath.join(*parts)


def strip_root(path: str) -> str:
    """Drop the top folder ('my-repo/src/a.py' -> 'src/a.py'): the folder the user picked, or the
    '<owner>-<repo>-<sha>' folder GitHub puts at the top of an archive."""
    _head, sep, rest = path.partition("/")
    return rest if sep and rest else path


def is_blocked_name(name: str) -> bool:
    lower = name.lower()
    return (
        lower in _BLOCKED_NAMES
        or lower.endswith(_BLOCKED_SUFFIXES)
        or any(p.match(lower) for p in _BLOCKED_PATTERNS)
    )


def classify(path: str, size: int, max_file_bytes: int) -> Verdict:
    """Whether a (normalised, root-stripped) path is kept, and if not, why."""
    parts = path.split("/")
    if any(p.lower() in EXCLUDED_DIRS for p in parts[:-1]):
        return Verdict(False, "excluded_folder")
    name = parts[-1]
    lower = name.lower()
    if is_blocked_name(name):
        return Verdict(False, "secret_file")
    if lower in _NOISE_NAMES or lower.endswith(_NOISE_SUFFIXES):
        return Verdict(False, "generated")
    language = _NAMED_FILES.get(lower) or LANGUAGES.get(posixpath.splitext(lower)[1], "")
    if not language:
        return Verdict(False, "unsupported_type")
    if size > max_file_bytes:
        return Verdict(False, "too_large")
    return Verdict(True, "kept", language)


def decode_text(data: bytes) -> str | None:
    """UTF-8 text, or None for binary content (NUL bytes or invalid UTF-8)."""
    if b"\x00" in data:
        return None
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return text.removeprefix("\ufeff")
