# platform-api

The backend modular monolith for the AI-Powered SDLC Platform
([ADR-0002](../../docs/adr/0002-modular-monolith-first.md)).

**Status:** foundation delivered in **Phase 1.3** — config, structured logging, error envelope,
request IDs, `/api/v1` health endpoints, actor context and module-boundary checks.
No database yet (Phase 1.4) and no business modules yet (from Phase 2.1).

## Stack

Python 3.12 · FastAPI · Pydantic 2 · pydantic-settings · Uvicorn ·
pytest · Ruff · mypy (strict). Dependencies are locked in `uv.lock`.

## Prerequisites

- [uv](https://docs.astral.sh/uv/) 0.12+ (uses Python 3.12 from `.python-version`)

## Commands

Run from `services/platform-api/`:

| Command | What it does |
|---|---|
| `uv sync` | Create `.venv` and install the locked dependencies |
| `uv run uvicorn app.main:app --reload --port 8000` | Start the API at http://localhost:8000 |
| `uv run pytest` | Run the automated tests |
| `uv run ruff check .` | Lint |
| `uv run ruff format .` | Format |
| `uv run mypy` | Strict type check |

API docs (Swagger UI): http://localhost:8000/docs — **only when `APP_ENV=local`**.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/health/live` | Process is running |
| GET | `/api/v1/health/ready` | Ready for traffic (database check added in 1.4) |
| GET | `/api/v1/meta` | Service name, version, environment (no secrets or hostnames) |

Every response has an `X-Request-ID` header. Errors always use one envelope:

```json
{"error": {"code": "not_found", "message": "…", "details": null, "request_id": "…"}}
```

## Configuration

Environment variables with the `APP_` prefix, or a local git-ignored `.env`
(copy `.env.example`). Invalid values stop the service at startup.

| Variable | Default | Allowed |
|---|---|---|
| `APP_ENV` | `local` | `local`, `test`, `staging`, `production` |
| `APP_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` |
| `APP_CORS_ORIGINS` | `http://localhost:5173` | Comma-separated origins; no wildcards, paths or credentials |

Secrets (from Phase 1.4) are typed `SecretStr` and, outside local, come from the in-region
secrets manager — see [configuration](../../docs/architecture/configuration.md).

## Layout

```
app/
├── main.py            # create_app(): middleware, error handlers, /api/v1 router
├── core/              # technical only: config, logging, errors, middleware
├── api/v1/            # router aggregation + health endpoints
├── shared/actor.py    # Actor + get_current_actor() (local developer actor until Stage 3)
└── modules/           # business modules, one folder per logical service (from Phase 2.1)
tests/                 # pytest suite, incl. test_module_boundaries.py
```

## Rules enforced by tests

- **Module boundaries:** a module imports another module only via its `contracts`;
  `core`/`shared` never import modules or the API layer; `api` uses only module `api`/`contracts`.
- **Logs:** JSON, with request ID; never bodies, headers or query strings.
- **Errors:** one envelope; no stack traces or input values returned to clients.
- **Local-only features:** API docs and the local developer actor are refused unless `APP_ENV=local`.
