# Services

Each subfolder is one independently deployable backend service.

**Status:** `platform-api` foundation delivered in **Phase 1.3** — see [platform-api/README.md](platform-api/README.md).

## Services (current and planned)

| Service | Purpose | Phase |
|---|---|---|
| `platform-api` | Modular monolith hosting all logical service modules | 1.3 |
| `ai-gateway` *(possible)* | Extracted `ai_providers` module, if isolation is needed | Stage 4 |

See [ADR-0002](../docs/adr/0002-modular-monolith-first.md) for when a module becomes its own service.

## Conventions for every service

```
services/<service>/
├── app/
│   ├── main.py          # application entry point
│   ├── core/            # config, logging, errors (technical only)
│   ├── api/v1/          # versioned router aggregation
│   ├── shared/          # DB base, IDs, timestamps, actor context (technical only)
│   └── modules/
│       └── <module>/
│           ├── api.py         # HTTP routes for this module
│           ├── schemas.py     # Pydantic request/response models
│           ├── models.py      # SQLAlchemy tables (this module's schema only)
│           ├── repository.py  # data access for this module's tables only
│           ├── service.py     # business logic
│           └── contracts.py   # the only interface other modules may call
├── alembic/             # migrations
├── tests/
├── pyproject.toml
└── Dockerfile
```

## Rules

1. A module owns its PostgreSQL schema; no other module touches its tables.
2. Cross-module calls go through `contracts.py` only; no cross-schema foreign keys
   (enforced by `tests/test_module_boundaries.py`).
3. Every service call receives an **actor context**; no single-user assumptions.
4. Type hints everywhere; Pydantic for all input/output validation.
5. Tests with Pytest; synthetic data only.
6. Configuration via a typed settings object; secrets never in code
   (see [configuration](../docs/architecture/configuration.md)).
