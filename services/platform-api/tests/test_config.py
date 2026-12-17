import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings
from app.main import create_app
from tests.conftest import SettingsFactory


def test_defaults(make_settings: SettingsFactory) -> None:
    settings = make_settings()
    assert settings.env == "local"
    assert settings.log_level == "INFO"
    assert settings.cors_origins == ("http://localhost:5173",)
    assert settings.docs_enabled is True


def test_reads_environment_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("APP_LOG_LEVEL", "debug")
    monkeypatch.setenv("APP_CORS_ORIGINS", "https://a.example.test, https://b.example.test/")
    settings = Settings(_env_file=None)
    assert settings.env == "test"
    assert settings.log_level == "DEBUG"
    assert settings.cors_origins == ("https://a.example.test", "https://b.example.test")


def test_settings_are_immutable(make_settings: SettingsFactory) -> None:
    settings = make_settings()
    with pytest.raises(ValidationError):
        settings.env = "production"  # type: ignore[misc]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("env", "prod"),
        ("log_level", "VERBOSE"),
        ("cors_origins", "*"),
        ("cors_origins", "https://*.example.test"),
        ("cors_origins", "localhost:5173"),
        ("cors_origins", "https://example.test/path"),
        ("cors_origins", "https://user:pw@example.test"),
    ],
)
def test_invalid_values_fail_fast(make_settings: SettingsFactory, field: str, value: str) -> None:
    with pytest.raises(ValidationError):
        make_settings(**{field: value})


@pytest.mark.parametrize("env", ["test", "staging", "production"])
def test_api_docs_disabled_outside_local(make_settings: SettingsFactory, env: str) -> None:
    extra = (
        {}
        if env == "test"
        else {
            "auth_mode": "oidc",
            "oidc_issuer": "https://idp.example.test",
            "oidc_audience": "sdlc",
            "oidc_jwks_url": "https://idp.example.test/jwks",
        }
    )
    with TestClient(create_app(make_settings(env=env, **extra))) as client:
        assert client.get("/docs").status_code == 404
        assert client.get("/openapi.json").status_code == 404


def test_api_docs_enabled_locally(client: TestClient) -> None:
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200


@pytest.mark.parametrize("env", ["staging", "production"])
def test_local_auth_mode_refused_outside_local(make_settings: SettingsFactory, env: str) -> None:
    with pytest.raises(ValidationError, match="only allowed"):
        make_settings(env=env, auth_mode="local")


def test_oidc_mode_requires_issuer_audience_and_https_jwks(make_settings: SettingsFactory) -> None:
    with pytest.raises(ValidationError, match="OIDC mode requires"):
        make_settings(env="production", auth_mode="oidc")
    with pytest.raises(ValidationError, match="https"):
        make_settings(
            env="production",
            auth_mode="oidc",
            oidc_issuer="https://idp.example.test",
            oidc_audience="sdlc",
            oidc_jwks_url="http://idp.example.test/jwks",
        )


def test_oidc_mode_rejects_symmetric_algorithms(make_settings: SettingsFactory) -> None:
    with pytest.raises(ValidationError, match="asymmetric"):
        make_settings(
            env="production",
            auth_mode="oidc",
            oidc_issuer="https://idp.example.test",
            oidc_audience="sdlc",
            oidc_jwks_url="https://idp.example.test/jwks",
            oidc_algorithms="HS256",
        )


def test_cors_allows_only_configured_origins(client: TestClient) -> None:
    allowed = client.options(
        "/api/v1/health/live",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
    )
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"

    denied = client.options(
        "/api/v1/health/live",
        headers={"Origin": "https://evil.example.test", "Access-Control-Request-Method": "GET"},
    )
    assert "access-control-allow-origin" not in denied.headers
