# ADR-0001: Monorepo structure

- **Status:** Accepted
- **Date:** 2026-12-15
- **Phase:** 1.1

## Context

The platform has one web frontend and several backend services (initially one). It will be built
incrementally by a small team, with documentation and decisions that must stay in sync with the
code for audit purposes.

## Decision

Use a single repository with top-level folders:

- `frontend/` — the React web application
- `services/` — one subfolder per deployable backend service
- `docs/` — product, architecture, roadmap and ADRs
- `infra/` — added in Phase 1.4 (Docker Compose, database init)

Frontend and backend have separate toolchains and communicate only through the versioned HTTP API.

## Consequences

- One place to review changes across UI, API and docs; easier traceability for auditors.
- Atomic changes when an API and its UI change together.
- Requires per-folder tooling and CI paths (added when CI is introduced).
- If teams or release cycles diverge strongly later, services can move to separate repositories.

## Alternatives considered

- **Polyrepo (one repo per service/frontend):** more isolation, but more coordination overhead and
  harder cross-cutting changes at this stage.
