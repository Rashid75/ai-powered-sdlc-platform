# ADR-0003: Configuration and secrets

- **Status:** Accepted
- **Date:** 2026-12-15
- **Phase:** 1.1

## Context

The platform will hold database credentials, AI provider keys, Jira tokens and IdP secrets. It
operates under PDPL and the SAMA Cybersecurity Framework, which require secrets protection,
least privilege and auditability. AI model choices must change without code changes.

## Decision

1. Static config comes from **environment variables**, validated at startup with a typed
   `pydantic-settings` class per service; the service fails fast on invalid config.
2. Local development uses a git-ignored `.env`, created from a committed `.env.example` that
   contains no real values.
3. Deployed environments read secrets from an **in-region secrets manager**.
4. Runtime business configuration (templates, AI authority, model routing, limits) lives in the
   owning module's database tables, changes through the API, and is audited.
5. Secrets are referenced **by name** from runtime config; values are never stored in the database,
   frontend, logs or repository.
6. The frontend receives only public `VITE_*` values.

Details: [configuration.md](../architecture/configuration.md).

## Consequences

- A model or provider switch is a configuration change with an audit trail.
- Leaked repository content does not expose credentials.
- Requires selecting an approved secrets manager before the first deployed environment (Stage 8,
  or earlier if a shared test environment is needed).

## Alternatives considered

- **Config files committed per environment:** simple, but risks committing secrets.
- **Secrets in the database (encrypted):** couples secret rotation to the application and widens
  the blast radius of a database compromise.
