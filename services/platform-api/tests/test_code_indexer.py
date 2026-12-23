"""The code indexer: structure out, never code, from untrusted files (no database)."""

from app.modules.code_sources import indexer
from app.modules.code_sources.indexer import extract, rule_value


def _kinds(path: str, language: str, text: str) -> set[tuple[str, str, str | None, int]]:
    return {(s.kind, s.name, s.detail, s.line) for s in extract(path, language, text).symbols}


def test_python_classes_functions_routes_entities_and_rules() -> None:
    text = (
        "from fastapi import APIRouter\n"
        "MAX_DAILY_LIMIT = 50000\n"
        "CURRENCY = 'SAR'\n"
        "API_KEY = 'abc'\n"
        "FEE_RATE = -0.5\n"
        "LONG_TEXT = 'this is a sentence, not an enum value'\n"
        "class Transfer(Base):\n"
        "    __tablename__ = 'transfers'\n"
        "    RETRY_LIMIT = 3\n"
        "    def apply(self): ...\n"
        "@router.post('/transfers')\n"
        "async def create(): ...\n"
        "@app.route('/legacy', methods=['GET', 'POST'])\n"
        "def legacy(): ...\n"
    )
    found = _kinds("svc.py", "Python", text)
    assert ("rule", "MAX_DAILY_LIMIT", "50000", 2) in found
    assert ("rule", "CURRENCY", "SAR", 3) in found
    assert ("rule", "FEE_RATE", "-0.5", 5) in found
    assert not any(n in ("API_KEY", "LONG_TEXT") for _k, n, _d, _l in found)
    assert ("entity", "Transfer", "table transfers", 7) in found
    assert ("rule", "Transfer.RETRY_LIMIT", "3", 9) in found
    assert ("function", "Transfer.apply", None, 10) in found
    assert ("route", "create", "POST /transfers", 12) in found
    assert ("route", "legacy", "GET,POST /legacy", 14) in found


def test_broken_python_still_lists_top_level_definitions() -> None:
    found = _kinds("x.py", "Python", "def ok():\n    pass\nclass Broken(:\n")
    assert ("function", "ok", None, 1) in found
    assert ("class", "Broken", None, 3) in found


def test_java_spring_jpa_and_constants() -> None:
    text = (
        '@Entity\n@Table(name = "accounts")\npublic class Account {\n'
        "  public static final int MAX_ACCOUNTS = 5;\n"
        '  private static final String SECRET_TOKEN = "x";\n}\n'
        "@RestController\nclass AccountController {\n"
        '  @GetMapping("/accounts/{id}")\n  Account get() { return null; }\n}\n'
    )
    found = _kinds("A.java", "Java", text)
    assert ("entity", "Account", "table accounts", 1) in found
    assert ("rule", "MAX_ACCOUNTS", "5", 4) in found
    assert ("route", "GET /accounts/{id}", "GET /accounts/{id}", 9) in found
    assert not any(n == "SECRET_TOKEN" for _k, n, _d, _l in found)


def test_csharp_go_sql_and_prisma() -> None:
    cs = _kinds(
        "C.cs",
        "C#",
        'public class PayController {\n  [HttpPost("pay")]\n  public void Pay() {}\n'
        "  public const decimal MaxAmount = 100.5m;\n  public DbSet<Payment> Payments { get; }\n}",
    )
    assert ("route", "POST pay", "POST pay", 2) in cs
    assert ("rule", "MaxAmount", "100.5", 4) in cs
    assert ("entity", "Payment", "DbSet Payments", 5) in cs
    go = _kinds(
        "m.go",
        "Go",
        "package main\nconst (\n\tMaxRetries = 3\n)\ntype Order struct {}\n"
        'func main() { r.HandleFunc("/orders", h) }\n',
    )
    assert ("rule", "MaxRetries", "3", 3) in go
    assert ("class", "Order", None, 5) in go
    assert ("route", "ANY /orders", "ANY /orders", 6) in go
    assert ("entity", "ledger", "table ledger", 1) in _kinds(
        "s.sql", "SQL", "CREATE TABLE IF NOT EXISTS ledger (id int);"
    )
    assert ("entity", "User", "Prisma model", 1) in _kinds(
        "schema.prisma", "Prisma", "model User {\n id Int\n}"
    )


def test_manifests_are_parsed_as_data() -> None:
    def deps(name: str, text: str) -> list[tuple[str, str, str | None]]:
        return [(d.ecosystem, d.name, d.version) for d in extract(name, "", text).dependencies]

    assert deps("package.json", '{"dependencies": {"react": "^19.0.0"}}') == [
        ("npm", "react", "^19.0.0")
    ]
    assert deps("pyproject.toml", '[project]\ndependencies = ["httpx>=0.27", "pydantic"]') == [
        ("pypi", "httpx", ">=0.27"),
        ("pypi", "pydantic", None),
    ]
    assert deps(
        "pom.xml",
        "<project><dependencies><dependency><groupId>org.x</groupId>"
        "<artifactId>core</artifactId><version>1.2</version></dependency></dependencies></project>",
    ) == [("maven", "org.x:core", "1.2")]
    assert deps("go.mod", "module m\nrequire (\n\tgithub.com/a/b v1.2.3\n)") == [
        ("go", "github.com/a/b", "v1.2.3")
    ]
    assert deps(
        "App.csproj",
        '<Project><ItemGroup><PackageReference Include="Dapper" '
        'Version="2.1" /></ItemGroup></Project>',
    ) == [("nuget", "Dapper", "2.1")]
    assert deps("build.gradle", "implementation 'com.x:lib:3.0'") == [("maven", "com.x:lib", "3.0")]
    assert deps("requirements.txt", "# c\n-r other.txt\nDjango==5.0 ; python_version>'3'\n") == [
        ("pypi", "Django", "==5.0")
    ]


def test_hostile_manifests_and_huge_files_do_not_break_the_index() -> None:
    bomb = (
        '<?xml version="1.0"?><!DOCTYPE l [<!ENTITY a "aaaaaaaaaa">'
        '<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;">]><project>&b;</project>'
    )
    assert extract("pom.xml", "XML", bomb).dependencies == []  # entities refused, no expansion
    assert extract("package.json", "JSON", "{not json").dependencies == []
    many = "\n".join(f"def f{i}(): pass" for i in range(indexer.MAX_SYMBOLS_PER_FILE + 50))
    assert len(extract("big.py", "Python", many).symbols) == indexer.MAX_SYMBOLS_PER_FILE
    long_name = "def " + "x" * 500 + "(): pass\n"
    assert len(extract("n.py", "Python", long_name).symbols[0].name) == indexer.NAME_MAX


def test_rule_values_keep_only_numbers_booleans_and_short_words() -> None:
    assert rule_value("LIMIT", 10) == "10"
    assert rule_value("ENABLED", True) == "true"
    assert rule_value("MODE", "STRICT") == "STRICT"
    assert rule_value("GREETING", "hello world") is None
    assert rule_value("DB_PASSWORD", 1234) is None
    assert rule_value("VALUE", "[REDACTED:key]") is None


def test_unexpected_errors_are_logged_without_their_message() -> None:
    from app.modules.code_sources.analysis import safe_trace

    try:
        raise ValueError("password=hunter2 in the file")
    except ValueError as exc:
        trace = safe_trace(exc)
    assert trace.startswith("ValueError at test_unexpected_errors_are_logged_without_their_message")
    assert "hunter2" not in trace
