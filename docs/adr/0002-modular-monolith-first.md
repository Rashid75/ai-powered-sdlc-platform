# ADR-0002: Modular monolith first, extract services when justified

- **Status:** Accepted
- **Date:** 2026-12-15
- **Phase:** 1.1

## Context

The target architecture has 13 logical services (see
[service-boundaries.md](../architecture/service-boundaries.md)). Deploying them as independent
microservices from day one would add network calls, distributed transactions, deployment and
monitoring overhead before any business feature exists.

## Decision

- Build one FastAPI application, `services/platform-api`, organised into **modules** — one per
  logical service.
- Enforce boundaries from the start:
  - one PostgreSQL **schema per module**; only the owning module touches its tables;
  - modules call each other only via `contracts.py`;
  - no cross-schema foreign keys;
  - technical code only in `core/` and `shared/`.
- Extract a module into its own service only for a concrete reason: security isolation (e.g. AI
  credentials and egress), workload (background agent runs), resilience (external integrations),
  scale, or team ownership.
- Introduce extra infrastructure (Redis, broker, workers, object storage, vector search,
  Kubernetes) only in the phase that needs it.

## Consequences

- Fast to build and test; one deployment while the product takes shape.
- Data ownership is visible in the database itself, which supports audit and data-minimisation
  reviews.
- Extraction is mechanical: replace in-process `contracts.py` calls with HTTP/events.
- Risk: boundaries erode if rules are only conventions. Mitigation: an automated import-boundary
  check (Phase 1.3) and code review.

## Alternatives considered

- **Microservices from day one:** matches the end state but front-loads operational complexity.
- **Unstructured monolith:** fastest at first, but makes later extraction and data-ownership audit
  very hard.
