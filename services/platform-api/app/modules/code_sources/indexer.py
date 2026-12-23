"""Extracts the structure of one source file into index rows: classes, functions, API routes,
database entities, business-rule constants and declared dependencies, each with its line.

Runs on the *redacted* text while it is in memory and returns names and references only. The text
itself, and any snippet of it, is never returned, so it cannot reach the database. Nothing here
runs, imports or evaluates repository code: Python is parsed with `ast` (parsing only), other
languages are matched with bounded regular expressions, and manifests are parsed as data.
Repository content is untrusted: every value is length-capped, and a file that cannot be parsed
simply yields fewer rows.

A constant's value is kept only when it is a number, a boolean or a short word (an enum-like
value such as "SAR"), and never for a name that suggests a credential."""

import ast
import json
import re
import tomllib
from dataclasses import dataclass, field
from posixpath import basename
from xml.etree.ElementTree import ParseError

from defusedxml import ElementTree as SafeXml  # type: ignore[import-untyped]

MAX_SYMBOLS_PER_FILE = 400
MAX_DEPENDENCIES_PER_FILE = 500
NAME_MAX = 200
DETAIL_MAX = 200
# Deeply nested code can exhaust the parser; such files fall back to the regular expressions.
MAX_PYTHON_BYTES = 512 * 1024

_SENSITIVE = re.compile(r"(?i)secret|passw|pwd|token|api_?key|private|credential|salt|auth")
_SHORT_WORD = re.compile(r"^[A-Za-z][A-Za-z0-9_.\-]{0,31}$")
_CONSTANT_NAME = re.compile(r"^[A-Z][A-Z0-9_]{2,}$")
_HTTP_METHODS = ("get", "post", "put", "patch", "delete", "head", "options")


@dataclass(frozen=True)
class SymbolRow:
    line: int
    kind: str  # class | function | route | entity | rule
    name: str
    detail: str | None = None


@dataclass(frozen=True)
class DependencyRow:
    ecosystem: str
    name: str
    version: str | None = None


@dataclass
class Extract:
    symbols: list[SymbolRow] = field(default_factory=list)
    dependencies: list[DependencyRow] = field(default_factory=list)

    def symbol(self, line: int, kind: str, name: str, detail: str | None = None) -> None:
        name = name.strip()
        if not name or len(self.symbols) >= MAX_SYMBOLS_PER_FILE:
            return
        self.symbols.append(
            SymbolRow(max(line, 1), kind, name[:NAME_MAX], detail[:DETAIL_MAX] if detail else None)
        )

    def dependency(self, ecosystem: str, name: str, version: str | None = None) -> None:
        name = name.strip()
        if not name or len(self.dependencies) >= MAX_DEPENDENCIES_PER_FILE:
            return
        version = (version or "").strip()[:100] or None
        self.dependencies.append(DependencyRow(ecosystem, name[:NAME_MAX], version))


def rule_value(name: str, value: object) -> str | None:
    """The value to record for a business-rule constant, or None when it is not kept."""
    if _SENSITIVE.search(name):
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return str(value)[:40]
    if isinstance(value, str) and _SHORT_WORD.match(value) and "[REDACTED" not in value:
        return value
    return None


def extract(path: str, language: str, text: str) -> Extract:
    out = Extract()
    name = basename(path).lower()
    try:
        _manifest(name, text, out)
        if language == "Python":
            _python(text, out)
        elif language in ("JavaScript", "TypeScript"):
            _javascript(text, out)
        elif language in ("Java", "Kotlin"):
            _java(text, out)
        elif language == "C#":
            _csharp(text, out)
        elif language == "Go":
            _go(text, out)
        elif language == "SQL":
            _sql(text, out)
        elif name.endswith(".prisma"):
            _prisma(text, out)
    except (ValueError, TypeError, RecursionError, MemoryError, ParseError):
        pass  # untrusted input: keep whatever was found before the failure
    return out


def _line(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


# ---------------------------------------------------------------- Python (ast, parse only)


def _python(text: str, out: Extract) -> None:
    if len(text) > MAX_PYTHON_BYTES:
        _python_regex(text, out)
        return
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        _python_regex(text, out)
        return
    _python_body(tree.body, out, prefix="")


def _python_body(body: list[ast.stmt], out: Extract, prefix: str) -> None:
    for node in body:
        if isinstance(node, ast.ClassDef):
            _python_class(node, out, prefix)
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            out.symbol(node.lineno, "function", prefix + node.name)
            for deco in node.decorator_list:
                route = _python_route(deco)
                if route:
                    out.symbol(node.lineno, "route", prefix + node.name, route)
        elif isinstance(node, ast.Assign | ast.AnnAssign):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            value = node.value
            for t in targets:
                if isinstance(t, ast.Name) and _CONSTANT_NAME.match(t.id):
                    _python_rule(t.id, value, node.lineno, out, prefix)


def _python_class(node: ast.ClassDef, out: Extract, prefix: str) -> None:
    out.symbol(node.lineno, "class", prefix + node.name)
    bases = {_dotted(b) for b in node.bases}
    table = None
    for stmt in node.body:
        if isinstance(stmt, ast.Assign):
            for t in stmt.targets:
                if isinstance(t, ast.Name) and t.id == "__tablename__":
                    value = stmt.value
                    if isinstance(value, ast.Constant) and isinstance(value.value, str):
                        table = value.value
    django = any(b.endswith("Model") and b.startswith("models.") for b in bases)
    if table or django:
        out.symbol(node.lineno, "entity", node.name, f"table {table}" if table else "Django model")
    for stmt in node.body:
        if isinstance(stmt, ast.FunctionDef | ast.AsyncFunctionDef):
            if not stmt.name.startswith("__"):
                out.symbol(stmt.lineno, "function", f"{node.name}.{stmt.name}")
            for deco in stmt.decorator_list:
                route = _python_route(deco)
                if route:
                    out.symbol(stmt.lineno, "route", f"{node.name}.{stmt.name}", route)
        elif isinstance(stmt, ast.Assign):
            for t in stmt.targets:
                if isinstance(t, ast.Name) and _CONSTANT_NAME.match(t.id):
                    _python_rule(t.id, stmt.value, stmt.lineno, out, f"{node.name}.")


def _python_rule(name: str, value: ast.expr | None, line: int, out: Extract, prefix: str) -> None:
    if isinstance(value, ast.UnaryOp) and isinstance(value.op, ast.USub):
        inner = value.operand
        if isinstance(inner, ast.Constant) and isinstance(inner.value, int | float):
            value = ast.Constant(-inner.value)
    if isinstance(value, ast.Constant):
        kept = rule_value(name, value.value)
        if kept is not None:
            out.symbol(line, "rule", prefix + name, kept)


def _dotted(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return f"{_dotted(node.value)}.{node.attr}"
    return ""


def _python_route(deco: ast.expr) -> str | None:
    """`@app.get("/x")`, `@router.post(...)`, `@app.route("/x", methods=["POST"])`,
    `@api_view(["GET"])` is ignored (no path)."""
    if not isinstance(deco, ast.Call) or not isinstance(deco.func, ast.Attribute):
        return None
    method = deco.func.attr.lower()
    if method not in (*_HTTP_METHODS, "route", "api_route", "websocket"):
        return None
    if not deco.args or not isinstance(deco.args[0], ast.Constant):
        return None
    path = deco.args[0].value
    if not isinstance(path, str) or not path.startswith("/"):
        return None
    if method in ("route", "api_route"):
        methods = "GET"
        for kw in deco.keywords:
            if kw.arg == "methods" and isinstance(kw.value, ast.List | ast.Tuple):
                names = [
                    e.value
                    for e in kw.value.elts
                    if isinstance(e, ast.Constant) and isinstance(e.value, str)
                ]
                methods = ",".join(n.upper() for n in names) or methods
        return f"{methods} {path}"
    return f"{method.upper()} {path}"


_PY_DEF = re.compile(r"^(\s*)(?:async\s+)?(def|class)\s+([A-Za-z_]\w*)", re.MULTILINE)


def _python_regex(text: str, out: Extract) -> None:
    for m in _PY_DEF.finditer(text):
        if not m.group(1):
            out.symbol(
                _line(text, m.start()), "class" if m.group(2) == "class" else "function", m.group(3)
            )


# ---------------------------------------------------------------- other languages (regex)

_JS_CLASS = re.compile(
    r"^\s*(?:export\s+)?(?:default\s+)?(?:abstract\s+)?class\s+([A-Za-z_$][\w$]*)", re.MULTILINE
)
_JS_FUNC = re.compile(
    r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*([A-Za-z_$][\w$]*)"
    r"|^\s*(?:export\s+)?const\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?\([^)]{0,200}\)\s*=>",
    re.MULTILINE,
)
_JS_ROUTE = re.compile(
    r"\b(?:app|router|server|api|route[rs]?)\s*\.\s*(get|post|put|patch|delete)\s*\(\s*['\"`](/[^'\"`\s]{0,180})",
    re.IGNORECASE,
)
_NEST_ROUTE = re.compile(r"@(Get|Post|Put|Patch|Delete)\(\s*['\"]?([^'\")]{0,180})")
_JS_CONST = re.compile(
    r"^\s*(?:export\s+)?const\s+([A-Z][A-Z0-9_]{2,})\s*(?::\s*\w+\s*)?=\s*"
    r"(-?\d+(?:\.\d+)?|true|false|['\"][A-Za-z][\w.\-]{0,31}['\"])\s*;?\s*$",
    re.MULTILINE,
)
_TYPEORM = re.compile(
    r"@Entity\(\s*(?:['\"]([\w.]+)['\"])?[^)]{0,100}\)\s*(?:export\s+)?class\s+(\w+)"
)


def _scalar(raw: str) -> object:
    raw = raw.strip()
    if raw in ("true", "false"):
        return raw == "true"
    if raw[:1] in "'\"":
        return raw[1:-1]
    number = raw.rstrip("LlMmDdFf_")  # type suffixes: 10L, 2.5m, 1.0f
    try:
        return float(number) if "." in number else int(number)
    except ValueError:
        return None


def _rules(pattern: re.Pattern[str], text: str, out: Extract) -> None:
    for m in pattern.finditer(text):
        kept = rule_value(m.group(1), _scalar(m.group(2)))
        if kept is not None:
            out.symbol(_line(text, m.start(1)), "rule", m.group(1), kept)


def _javascript(text: str, out: Extract) -> None:
    for m in _JS_CLASS.finditer(text):
        out.symbol(_line(text, m.start(1)), "class", m.group(1))
    for m in _JS_FUNC.finditer(text):
        out.symbol(_line(text, m.start()), "function", m.group(1) or m.group(2))
    for m in _JS_ROUTE.finditer(text):
        route = f"{m.group(1).upper()} {m.group(2)}"
        out.symbol(_line(text, m.start()), "route", route, route)
    for m in _NEST_ROUTE.finditer(text):
        route = f"{m.group(1).upper()} {m.group(2).strip() or '/'}"
        out.symbol(_line(text, m.start()), "route", route, route)
    for m in _TYPEORM.finditer(text):
        out.symbol(
            _line(text, m.start()),
            "entity",
            m.group(2),
            f"table {m.group(1)}" if m.group(1) else "TypeORM entity",
        )
    _rules(_JS_CONST, text, out)


_JAVA_TYPE = re.compile(
    r"^\s*(?:(?:public|private|protected|abstract|final|static|sealed|data|open|internal)\s+)*"
    r"(class|interface|enum|record|object)\s+([A-Za-z_]\w*)",
    re.MULTILINE,
)
_SPRING = re.compile(
    r"@(Get|Post|Put|Patch|Delete|Request)Mapping\s*(?:\(\s*(?:value\s*=\s*|path\s*=\s*)?"
    r"\{?\s*\"([^\"]{0,180})\")?"
)
_JPA = re.compile(
    r"@Entity\b(?:[\s\S]{0,200}?@Table\s*\(\s*name\s*=\s*\"([\w.]+)\")?"
    r"[\s\S]{0,300}?class\s+(\w+)"
)
_JAVA_CONST = re.compile(
    r"\b(?:static\s+final|final\s+static|const\s+val)\s+(?:[\w<>\[\]]+\s+)?([A-Z][A-Z0-9_]{2,})"
    r"\s*(?::\s*\w+\s*)?=\s*(-?\d+(?:\.\d+)?[LlDdFf]?|true|false|\"[A-Za-z][\w.\-]{0,31}\")\s*;?"
)


def _java(text: str, out: Extract) -> None:
    for m in _JAVA_TYPE.finditer(text):
        out.symbol(_line(text, m.start(2)), "class", m.group(2))
    for m in _SPRING.finditer(text):
        method = "ANY" if m.group(1) == "Request" else m.group(1).upper()
        route = f"{method} {m.group(2) or '/'}"
        out.symbol(_line(text, m.start()), "route", route, route)
    for m in _JPA.finditer(text):
        out.symbol(
            _line(text, m.start()),
            "entity",
            m.group(2),
            f"table {m.group(1)}" if m.group(1) else "JPA entity",
        )
    _rules(_JAVA_CONST, text, out)


_CS_TYPE = re.compile(
    r"^\s*(?:(?:public|private|protected|internal|abstract|sealed|static|partial)\s+)*"
    r"(class|interface|enum|record|struct)\s+([A-Za-z_]\w*)",
    re.MULTILINE,
)
_CS_ROUTE = re.compile(r"\[(Http(Get|Post|Put|Patch|Delete)|Route)\s*(?:\(\s*\"([^\"]{0,180})\")?")
_CS_DBSET = re.compile(r"\bDbSet<\s*(\w+)\s*>\s+(\w+)")
_CS_CONST = re.compile(
    r"\bconst\s+\w+\s+([A-Z][A-Za-z0-9_]{2,})\s*=\s*(-?\d+(?:\.\d+)?[mMdDfF]?|true|false|"
    r"\"[A-Za-z][\w.\-]{0,31}\")\s*;"
)


def _csharp(text: str, out: Extract) -> None:
    for m in _CS_TYPE.finditer(text):
        out.symbol(_line(text, m.start(2)), "class", m.group(2))
    for m in _CS_ROUTE.finditer(text):
        method = (m.group(2) or "ANY").upper()
        route = f"{method} {m.group(3) or ''}".strip()
        out.symbol(_line(text, m.start()), "route", route, route)
    for m in _CS_DBSET.finditer(text):
        out.symbol(_line(text, m.start()), "entity", m.group(1), f"DbSet {m.group(2)}")
    _rules(_CS_CONST, text, out)


_GO_FUNC = re.compile(r"^func\s+(?:\([^)]{0,100}\)\s*)?([A-Za-z_]\w*)\s*\(", re.MULTILINE)
_GO_TYPE = re.compile(r"^type\s+([A-Za-z_]\w*)\s+(struct|interface)\b", re.MULTILINE)
_GO_ROUTE = re.compile(
    r"\.\s*(HandleFunc|Handle|GET|POST|PUT|PATCH|DELETE|Get|Post|Put|Patch|Delete)\s*\(\s*\"(/[^\"]{0,180})\""
)
_GO_CONST = re.compile(
    r"^\s*(?:const\s+)?([A-Z][A-Za-z0-9_]{2,})\s*(?:\w+\s*)?=\s*(-?\d+(?:\.\d+)?|true|false|"
    r"\"[A-Za-z][\w.\-]{0,31}\")\s*$",
    re.MULTILINE,
)


def _go(text: str, out: Extract) -> None:
    for m in _GO_TYPE.finditer(text):
        out.symbol(_line(text, m.start()), "class", m.group(1))
    for m in _GO_FUNC.finditer(text):
        out.symbol(_line(text, m.start()), "function", m.group(1))
    for m in _GO_ROUTE.finditer(text):
        verb = m.group(1).upper()
        method = "ANY" if verb.startswith("HANDLE") else verb
        route = f"{method} {m.group(2)}"
        out.symbol(_line(text, m.start()), "route", route, route)
    # Constants only inside const blocks or const lines, to avoid matching ordinary assignments.
    for block in re.finditer(r"^const\s*\(([\s\S]{0,20000}?)^\)", text, re.MULTILINE):
        for m in _GO_CONST.finditer(block.group(1)):
            kept = rule_value(m.group(1), _scalar(m.group(2)))
            if kept is not None:
                out.symbol(_line(text, block.start(1) + m.start(1)), "rule", m.group(1), kept)


_SQL_TABLE = re.compile(
    r"\bCREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[`\"\[]?([\w.]+)[`\"\]]?", re.IGNORECASE
)


def _sql(text: str, out: Extract) -> None:
    for m in _SQL_TABLE.finditer(text):
        out.symbol(_line(text, m.start()), "entity", m.group(1), f"table {m.group(1)}")


_PRISMA = re.compile(r"^model\s+(\w+)\s*\{", re.MULTILINE)


def _prisma(text: str, out: Extract) -> None:
    for m in _PRISMA.finditer(text):
        out.symbol(_line(text, m.start()), "entity", m.group(1), "Prisma model")


# ---------------------------------------------------------------- manifests (parsed as data)

_REQ_LINE = re.compile(
    r"^\s*([A-Za-z0-9][A-Za-z0-9._\-]*)\s*(?:\[[^\]]*\])?\s*([<>=!~]=?\s*[^;#\s]+)?"
)
_PEP508 = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._\-]*)\s*(?:\[[^\]]*\])?\s*([^;]*)")
_GO_REQUIRE = re.compile(r"^\s*([\w.\-]+(?:/[\w.\-]+)+)\s+(v[\w.\-+]+)", re.MULTILINE)
_GRADLE = re.compile(
    r"\b(?:implementation|api|compile|runtimeOnly|compileOnly|testImplementation)\s*\(?\s*"
    r"['\"]([\w.\-]+):([\w.\-]+)(?::([\w.\-]+))?['\"]"
)


def _manifest(name: str, text: str, out: Extract) -> None:
    if name.startswith("requirements") and name.endswith(".txt"):
        for raw in text.splitlines():
            line = raw.split("#", 1)[0].strip()
            if not line or line.startswith(("-", "git+", "http")):
                continue
            m = _REQ_LINE.match(line)
            if m:
                out.dependency("pypi", m.group(1), (m.group(2) or "").replace(" ", ""))
    elif name == "pyproject.toml":
        data = tomllib.loads(text)
        project = data.get("project") or {}
        for spec in list(project.get("dependencies") or []):
            m = _PEP508.match(str(spec))
            if m:
                out.dependency("pypi", m.group(1), m.group(2).replace(" ", ""))
        poetry = ((data.get("tool") or {}).get("poetry") or {}).get("dependencies") or {}
        for dep, version in poetry.items():
            if dep != "python":
                out.dependency("pypi", dep, version if isinstance(version, str) else None)
    elif name == "package.json":
        data = json.loads(text)
        if isinstance(data, dict):
            for section in ("dependencies", "devDependencies", "peerDependencies"):
                deps = data.get(section)
                if isinstance(deps, dict):
                    for dep, version in deps.items():
                        out.dependency("npm", str(dep), str(version) if version else None)
    elif name == "pom.xml":
        root = SafeXml.fromstring(text)
        for dep in root.iter():
            if not str(dep.tag).endswith("dependency"):
                continue
            fields = {str(c.tag).rsplit("}", 1)[-1]: (c.text or "").strip() for c in dep}
            if fields.get("groupId") and fields.get("artifactId"):
                out.dependency(
                    "maven", f"{fields['groupId']}:{fields['artifactId']}", fields.get("version")
                )
    elif name.endswith((".gradle", ".gradle.kts")):
        for m in _GRADLE.finditer(text):
            out.dependency("maven", f"{m.group(1)}:{m.group(2)}", m.group(3))
    elif name == "go.mod":
        for m in _GO_REQUIRE.finditer(text):
            out.dependency("go", m.group(1), m.group(2))
    elif name.endswith(".csproj"):
        root = SafeXml.fromstring(text)
        for ref in root.iter():
            if str(ref.tag).endswith("PackageReference") and ref.get("Include"):
                out.dependency("nuget", str(ref.get("Include")), ref.get("Version"))
