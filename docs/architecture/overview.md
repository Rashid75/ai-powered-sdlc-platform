# Architecture Overview

Living document — updated whenever a phase changes the architecture.

## 1. Shape of the system

```
┌──────────────────────────┐         HTTPS / JSON          ┌─────────────────────────────────┐
│ frontend (React SPA)     │ ────────── /api/v1/... ─────► │ services/platform-api (FastAPI) │
│ - no secrets             │                               │  modular monolith               │
│ - no business rules      │ ◄──────── JSON responses ──── │  ┌───────────────────────────┐  │
│ - UI-level hiding only   │                               │  │ modules (one per logical  │  │
└──────────────────────────┘                               │  │ service, own schema)      │  │
                                                           │  └───────────────────────────┘  │
                                                           └──────────────┬──────────────────┘
                                                                          │ SQLAlchemy
                                                                          ▼
                                                           ┌─────────────────────────────────┐
                                                           │ PostgreSQL (one server,         │
                                                           │  one schema per module)         │
                                                           └─────────────────────────────────┘
       Later (only when justified): AI providers (via ai_providers module only), a delivery tool/Teams
       (via integrations module only), background workers, object storage, vector search.
```

## 2. Layers inside a module

```
api.py          HTTP only: parse request, call service, map errors → HTTP
  │
service.py      Business rules; receives an actor context; no HTTP, no SQL
  │
repository.py   Data access for this module's tables only
  │
models.py       SQLAlchemy tables (in this module's schema)

schemas.py      Pydantic request/response models
contracts.py    The only functions other modules may call
```

Why: each layer can be tested on its own, business rules don't depend on FastAPI or SQL, and a
module can later be extracted into its own service by putting HTTP in front of `contracts.py`.

## 3. Request flow (target, once identity exists)

1. Browser sends `GET /api/v1/projects/{id}/requirements` with a session/token from the IdP.
2. `core` middleware assigns a correlation ID and validates authentication.
3. The module router resolves the **actor context** (user, roles, project membership).
4. The service checks authorisation, applies business rules, calls its repository.
5. Changes emit an **audit event** (who, what, when, before/after).
6. The response is a typed Pydantic schema; errors use one consistent error format.

Until Stage 3, the actor context is a fixed *local developer* actor provided by a single
dependency. No code assumes a single user or role, so real identity replaces it in one place.

## 4. Cross-cutting rules

| Concern | Rule |
|---|---|
| API versioning | All endpoints under `/api/v1`; breaking changes go to `/api/v2` |
| IDs | UUID primary keys; human-readable keys (REQ-014, US-002) are separate fields |
| Attribution | Every business record stores `created_by`, `updated_by`, timestamps |
| Audit | Append-only event log (Stage 3.4); never edited or deleted by the application |
| Errors | One error envelope: code, message, details, correlation ID |
| Logging | Structured (JSON) logs; no secrets or personal data in logs |
| Config | Typed settings from environment; fail fast if invalid (see [configuration](configuration.md)) |
| Data | Synthetic data only in development and tests |

## 5. AI architecture (Stages 4–6, planned)

```
workflows (deterministic orchestrator)
    │ asks for a task, e.g. "analyse requirement"
    ▼
agents (registry, config, execution, context, tools, evaluation)
    │ agent declares: task type, input/output schema, permitted tools
    ▼
ai_providers (task → model routing, limits, timeouts, retries, fallback, usage & cost)
    │ the ONLY module that holds provider credentials and calls external AI
    ▼
provider adapters (Anthropic, OpenAI, Google, Azure-hosted, …)
```

- Agents never name a provider or model in code; they name a **task type**.
- AI output is **structured** (validated against a schema) and stored as a *suggestion*.
- Only humans move items to *confirmed* or *approved*.
- Uploaded documents and imported issues are **untrusted input** (prompt-injection risk).

## 6. Evolution path

| When | Change | Trigger |
|---|---|---|
| Stages 1–2 | One frontend, one `platform-api`, one PostgreSQL, Docker Compose | — |
| Stage 4 | Possibly extract `ai_providers` to `services/ai-gateway` | Isolate credentials, egress and cost limits |
| Stage 5–6 | Add a background worker (+ broker) | Agent runs too slow for request/response |
| Stage 6–7 | Object storage; pgvector | Document volume; knowledge base search |
| Stage 8 | Extract further modules; Kubernetes; full observability | Scale, isolation or team ownership |

Each step is additive. Contracts and schema-per-module make extraction mechanical.

## 7. Related documents

- [Service boundaries](service-boundaries.md)
- [Domain model](domain-model.md)
- [Configuration](configuration.md)
- [ADRs](../adr/)
