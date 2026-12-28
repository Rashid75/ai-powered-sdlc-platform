# Configuration and Secrets

See [ADR-0003](../adr/0003-configuration-and-secrets.md) for the decision record.

## Kinds of configuration

| Kind | Where it lives | Examples | Introduced |
|---|---|---|---|
| Static application config | Environment variables, validated at startup by a typed `pydantic-settings` class | `APP_ENV`, `LOG_LEVEL`, `DATABASE_URL` | 1.3 |
| Local development values | `.env` (git-ignored), from a committed `.env.example` with no real values | — | 1.3 |
| Secrets | Local: environment variables. Deployed: an **in-region** secrets manager | DB password, AI provider keys, IdP client secret | 1.3 / 8.4 |
| Runtime business config | Database (owning module), changed through the API with audit | Templates, AI authority, model routing, limits, pricing | 2.5 / 4.x |
| Frontend config | Public `VITE_*` values only | `VITE_API_BASE_URL` | 1.2 |

## Rules

1. **No secrets in the repository** — ever. `.gitignore` blocks `.env*` (except `.env.example`),
   keys and credential files.
2. **No secrets in the frontend.** Anything in a `VITE_*` variable is public.
3. **No secrets in the database.** Runtime config refers to secrets **by name** (for example
   `secret_ref = "AI_CLAUDE"`); the value is resolved from the secrets manager at use time.
4. **No secrets or personal data in logs**, error messages or API responses.
5. **Fail fast.** The application refuses to start if required configuration is missing or invalid.
6. **One settings object per service**, injected as a dependency — no scattered `os.getenv` calls.
7. **Environment parity.** The same variable names in every environment; only values differ.

## Changing AI models

Switching provider or model is a runtime configuration change in the `ai_providers` module
(task → model and fallback), approved by a second administrator, with audit — not a code change. Provider credentials stay in the secrets
manager and are reachable only by `ai_providers`.

## Data residency

Secrets managers, databases, logs and backups must be hosted in a region approved for the data
they hold. Any configuration that sends data to an external provider (AI, a delivery tool, email) must
be reviewed against the data classification and cross-border rules before it is enabled.
