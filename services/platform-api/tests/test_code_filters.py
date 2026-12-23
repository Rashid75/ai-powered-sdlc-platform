"""Source-code filtering, secret redaction and repository-address parsing (no database).

Secret-shaped test values are assembled at run time so the repository never contains a string
that a secret scanner would report."""

import pytest

from app.core.errors import ValidationFailedError
from app.modules.code_sources import filters, redact
from app.modules.code_sources.github import parse_repository

MB = 1024 * 1024


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("src/app/main.py", "src/app/main.py"),
        ("src\\app\\main.py", "src/app/main.py"),
        ("./src//a.py", "src/a.py"),
        ("../etc/passwd", None),
        ("src/../../x.py", None),
        ("/etc/passwd", None),
        ("C:/Windows/x.py", None),
        ("a\x00.py", None),
        ("", None),
        ("x/" * 40 + "a.py", None),
    ],
)
def test_paths_are_normalised_or_refused(raw: str, expected: str | None) -> None:
    assert filters.normalise_path(raw) == expected


@pytest.mark.parametrize(
    ("path", "reason"),
    [
        ("src/app.py", "kept"),
        ("Dockerfile", "kept"),
        ("node_modules/react/index.js", "excluded_folder"),
        ("api/.git/config", "excluded_folder"),
        (".env", "secret_file"),
        ("config/.env.production", "secret_file"),
        ("certs/server.pem", "secret_file"),
        ("deploy/id_rsa", "secret_file"),
        ("secrets.yaml", "secret_file"),
        ("gcp/service-account-prod.json", "secret_file"),
        ("infra/prod.tfvars", "secret_file"),
        ("package-lock.json", "generated"),
        ("static/app.min.js", "generated"),
        ("logo.png", "unsupported_type"),
    ],
)
def test_files_are_kept_or_left_out_with_a_reason(path: str, reason: str) -> None:
    assert filters.classify(path, 100, MB).reason == reason


def test_large_and_binary_files_are_left_out() -> None:
    assert filters.classify("big.py", 2 * MB, MB).reason == "too_large"
    assert filters.decode_text(b"\x00\x01") is None
    assert filters.decode_text(b"\xff\xfe\xfa") is None
    assert filters.decode_text("\ufeffprint('x')".encode()) == "print('x')"


def test_root_folder_is_stripped() -> None:
    assert filters.strip_root("acme-payments-0abc123/src/a.py") == "src/a.py"
    assert filters.strip_root("README.md") == "README.md"


def test_secrets_and_financial_identifiers_are_redacted() -> None:
    gh = "gh" + "p_" + "A1b2C3d4" * 5
    aws = "AK" + "IA" + "Q7Z3K9X2M4N8P6R1"
    pem = "-----BEGIN RSA PRIVATE" + " KEY-----\nMIIBOgIBAAJBAK\n-----END RSA PRIVATE" + " KEY-----"
    card = "4111 1111 1111 1111"  # a well-known test card number (passes the Luhn check)
    iban = "SA" + "4420000001234567891234"
    source = (
        f'token = "{gh}"\n'
        f"aws = {aws}\n"
        f"{pem}\n"
        'db_password = "Sup3rS3cret!"\n'
        "url = postgres://app:hunter2pass@db.internal:5432/core\n"
        f"card = '{card}'\n"
        f"iban = {iban}\n"
        'api_key = "${API_KEY}"\n'  # a placeholder, not a secret
        "count = 1234567890123\n"  # a number that fails the Luhn check
    )
    result = redact.redact(source)
    for value in (gh, aws, "MIIBOgIBAAJBAK", "Sup3rS3cret!", "hunter2pass", card, iban):
        assert value not in result.text
    assert '"${API_KEY}"' in result.text
    assert "1234567890123" in result.text
    assert "postgres://app:[REDACTED:url_password]@db.internal" in result.text
    assert result.found == {
        "github_token": 1,
        "aws_access_key": 1,
        "private_key": 1,
        "assigned_secret": 1,
        "url_password": 1,
        "card_number": 1,
        "iban": 1,
    }


@pytest.mark.parametrize(
    ("value", "full_name"),
    [
        ("acme/payments", "acme/payments"),
        ("https://github.com/acme/payments", "acme/payments"),
        ("https://github.com/acme/payments.git/", "acme/payments"),
    ],
)
def test_repository_addresses_are_parsed(value: str, full_name: str) -> None:
    assert parse_repository(value, "github.com").full_name == full_name


@pytest.mark.parametrize(
    "value",
    [
        "https://evil.example/acme/payments",
        "http://github.com/acme/payments",
        "https://user:pw@github.com/acme/payments",
        "acme",
        "acme/payments/tree/main",
        "../x",
    ],
)
def test_other_repository_addresses_are_refused(value: str) -> None:
    with pytest.raises(ValidationFailedError):
        parse_repository(value, "github.com")
