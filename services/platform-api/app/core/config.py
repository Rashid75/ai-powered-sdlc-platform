"""Typed application settings.

All static configuration comes from environment variables prefixed ``APP_`` (or a local,
git-ignored ``.env`` file). Invalid values stop the application at startup.
Secrets must be typed ``SecretStr`` so they are masked when printed or logged.
"""

from functools import lru_cache
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import Request
from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

Environment = Literal["local", "test", "staging", "production"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="APP_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    env: Environment = "local"
    service_name: str = "platform-api"
    log_level: LogLevel = "INFO"
    cors_origins: Annotated[tuple[str, ...], NoDecode] = ("http://localhost:5173",)

    # Database (runtime login: row read/write only; migration login: schema owner).
    db_host: str = "localhost"
    db_port: int = 55432
    db_name: str = "sdlc"
    db_user: str = "sdlc_app"
    db_password: SecretStr = SecretStr("")
    db_migration_user: str = "sdlc_migrator"
    db_migration_password: SecretStr = SecretStr("")
    db_pool_size: int = 5
    db_connect_timeout_seconds: int = 3
    db_statement_timeout_ms: int = 15000

    # Authentication. "local" (developer user switcher) is allowed only in local/test.
    auth_mode: Literal["local", "oidc"] = "local"
    oidc_issuer: str = ""
    oidc_audience: str = ""
    oidc_jwks_url: str = ""
    oidc_algorithms: Annotated[tuple[str, ...], NoDecode] = ("RS256", "PS256", "ES256")
    # "amr" values that prove multi-factor authentication (required for approvals).
    oidc_mfa_amr_values: Annotated[tuple[str, ...], NoDecode] = ("mfa", "otp", "hwk", "swk")

    # Links in notifications point here (the web app, not the API).
    public_app_url: str = "http://localhost:5173"

    # Notification e-mail. "console" logs recipient and subject only (never the body).
    email_mode: Literal["off", "console", "smtp"] = "console"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: SecretStr = SecretStr("")
    smtp_from: str = "no-reply@example.test"
    smtp_starttls: bool = True
    reminder_interval_hours: int = 24
    escalate_after_reminders: int = 2

    # Document upload.
    upload_max_bytes: int = 10 * 1024 * 1024

    # Existing-system source code, read from GitHub only and never stored (limits per analysis).
    code_max_files: int = 5000
    code_max_total_bytes: int = 50 * 1024 * 1024
    code_max_file_bytes: int = 1024 * 1024
    # Code index rows per analysis (classes, functions, routes, entities, rules).
    code_max_symbols: int = 50_000
    # Incremental analysis: read only changed files when at most this many changed.
    code_incremental_enabled: bool = True
    code_incremental_max_changed: int = 300
    # Retention: per-file details are kept for the newest N completed analyses of a repository.
    code_keep_snapshot_details: int = 5
    # GitHub (or GitHub Enterprise Server): deployment configuration, never user input.
    # Access is through the platform's GitHub App only (see app/modules/code_sources/github.py):
    # github_app_id here, private key in APP_SECRET_GITHUB_APP_KEY.
    github_api_url: str = "https://api.github.com"
    github_web_host: str = "github.com"
    github_timeout_seconds: int = 60
    github_max_archive_bytes: int = 100 * 1024 * 1024
    # Hosts GitHub may redirect an archive download to (besides the API host). No credential is
    # ever sent there: the redirect URL carries its own short-lived authorisation. For GitHub
    # Enterprise Server, set the instance's download host(s).
    github_download_hosts: Annotated[tuple[str, ...], NoDecode] = ("codeload.github.com",)
    github_app_id: str = ""
    # The GitHub App's OAuth client id, for checking on GitHub which App installations the person
    # linking them may use. Its secret is APP_SECRET_GITHUB_APP_CLIENT_SECRET.
    github_app_client_id: str = ""
    # The App's URL name (github.com/apps/<slug>), for sending people to install it.
    github_app_slug: str = ""
    github_max_retries: int = 2
    github_max_retry_wait_seconds: int = 10

    # AI runs: hard ceilings that no database configuration can raise.
    ai_max_input_chars: int = 60_000
    # One attempt at a model call, and all attempts of one request together (retries and the
    # fallback). The second stays under agents.runner.STALE_AFTER.
    ai_request_timeout_seconds: int = 120
    ai_total_timeout_seconds: int = 240

    @field_validator("github_app_id")
    @classmethod
    def _check_app_id(cls, value: str) -> str:
        if value and not value.isdigit():
            raise ValueError("github_app_id must be the GitHub App's numeric id")
        return value

    @field_validator("log_level", mode="before")
    @classmethod
    def _upper_log_level(cls, value: object) -> object:
        return value.upper() if isinstance(value, str) else value

    @field_validator(
        "oidc_algorithms", "oidc_mfa_amr_values", "github_download_hosts", mode="before"
    )
    @classmethod
    def _split_csv(cls, value: object) -> object:
        if isinstance(value, str):
            return tuple(part.strip() for part in value.split(",") if part.strip())
        return value

    @model_validator(mode="after")
    def _check_auth(self) -> "Settings":
        if self.auth_mode == "local" and self.env not in {"local", "test"}:
            raise ValueError("APP_AUTH_MODE=local is only allowed when APP_ENV is local or test")
        if self.auth_mode == "oidc":
            missing = [
                name
                for name in ("oidc_issuer", "oidc_audience", "oidc_jwks_url")
                if not getattr(self, name)
            ]
            if missing:
                raise ValueError(f"OIDC mode requires: {', '.join(missing)}")
            if not self.oidc_jwks_url.startswith("https://"):
                raise ValueError("oidc_jwks_url must use https")
            if any(
                alg.upper().startswith("HS") or alg.lower() == "none"
                for alg in self.oidc_algorithms
            ):
                raise ValueError("only asymmetric OIDC signing algorithms are allowed")
        if self.email_mode == "smtp" and (not self.smtp_host or not self.smtp_starttls):
            raise ValueError("SMTP e-mail requires APP_SMTP_HOST and STARTTLS")
        return self

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return tuple(part.strip() for part in value.split(",") if part.strip())
        return value

    @field_validator("cors_origins")
    @classmethod
    def _validate_origins(cls, origins: tuple[str, ...]) -> tuple[str, ...]:
        for origin in origins:
            if "*" in origin:
                raise ValueError("wildcard CORS origins are not allowed")
            parts = urlsplit(origin)
            if parts.scheme not in {"http", "https"} or not parts.netloc:
                raise ValueError(f"invalid CORS origin: {origin!r}")
            if parts.path not in {"", "/"} or parts.query or parts.fragment:
                raise ValueError(f"CORS origin must not have a path or query: {origin!r}")
            if parts.username or parts.password:
                raise ValueError("CORS origin must not contain credentials")
        return tuple(origin.rstrip("/") for origin in origins)

    @property
    def is_local(self) -> bool:
        return self.env == "local"

    @property
    def docs_enabled(self) -> bool:
        """Interactive API docs are exposed only on developer machines."""
        return self.is_local


@lru_cache
def load_settings() -> Settings:
    """Settings for the running process, read once from the environment."""
    return Settings()


def get_settings(request: Request) -> Settings:
    """FastAPI dependency: the settings the current application was built with."""
    settings: Settings = request.app.state.settings
    return settings
