# Phase 1.4 — PostgreSQL, SQLAlchemy, Alembic and Docker

## What was built
- Local PostgreSQL 18.7 (alpine) in Docker Compose, bound to `127.0.0.1:55432`.
- Least-privilege database roles created by `infra/postgres/init/01-roles-and-databases.sh`.
- Shared SQLAlchemy 2.1 base, column mixins, engine and per-request session.
- Alembic configured with a dedicated history schema and a baseline migration.
- `/health/ready` checks the database (503 `degraded` when it does not answer).
- Database test harness: migrate down/up once per run, each test in a rolled-back transaction.
- `Dockerfile` for `platform-api` (multi-stage, non-root, health check) and an optional `api`
  Compose profile.

## Files
| File | Purpose |
|---|---|
| `infra/docker-compose.yml` | `db` service (always) and `api` service (`--profile api`) |
| `infra/.env.example` | Placeholder local passwords; real `infra/.env` is git-ignored |
| `infra/postgres/init/01-roles-and-databases.sh` | Roles, `sdlc` + `sdlc_test` databases, default privileges |
| `services/platform-api/app/shared/db/base.py` | `Base` (naming convention), `UUIDPrimaryKey` (`uuidv7()`), `Timestamps`, `ActorStamps`, `AuditedEntity` |
| `services/platform-api/app/shared/db/session.py` | `create_db_engine`, `make_session_factory`, `get_db_session` (`DbSession`), `check_database` |
| `services/platform-api/app/shared/db/registry.py` | Imports every module's `models.py` so metadata is complete |
| `services/platform-api/app/shared/db/migration_helpers.py` | `create_module_schema`, `drop_module_schema`, `make_append_only` |
| `services/platform-api/alembic.ini`, `alembic/env.py`, `alembic/script.py.mako` | Alembic setup |
| `services/platform-api/alembic/versions/0001_baseline.py` | Baseline migration |
| `services/platform-api/Dockerfile`, `.dockerignore` | Container image |
| `services/platform-api/tests/db_support.py`, `tests/test_database.py` | DB test harness and tests |

Modified: `app/core/config.py` (DB settings), `app/main.py` (engine, session factory, lifespan
dispose), `app/api/v1/health.py` (database readiness), `tests/conftest.py` (DB fixtures),
`pyproject.toml` (deps, `db` marker, isort config).

## Design decisions
| Decision | Reason |
|---|---|
| One database, **one schema per module** | Modular monolith (ADR-0002); data ownership visible in the database; easy later extraction |
| PostgreSQL 18 (not 19.0) | 19.0 is weeks old; 18 is mature and has native `uuidv7()` |
| Port **55432** | 5432 is already used on the development machine by another PostgreSQL |
| Roles: `sdlc_migrator` (owner, migrations only), `sdlc_app` (runtime, member of `sdlc_app_rw`) | Least privilege: the running API cannot alter schema (SAMA CSF) |
| `ALTER DEFAULT PRIVILEGES` + `GRANT USAGE ON SCHEMA` per module | New tables are usable by the app without manual grants; schema usage is explicit per migration |
| DB settings as separate fields, passwords `SecretStr` | No password inside a URL string that could be logged |
| Sync SQLAlchemy + psycopg 3 | Simpler code and tests; FastAPI runs sync endpoints in a thread pool |
| `statement_timeout` 15 s, `connect_timeout` 3 s | Fail fast instead of hanging requests |
| Alembic history in `platform_meta` schema | Keeps `public` empty; history separate from module data |
| Append-only helper (`make_append_only`) | Used by the audit log: UPDATE/DELETE revoked **and** blocked by trigger |

## Database migrations
| Revision | Change |
|---|---|
| `0001_baseline` | No tables. `env.py` creates schema `platform_meta` for `alembic_version`. |

## How to run
```
cd infra
copy .env.example .env          # set your own local passwords
docker compose up -d db
cd ..\services\platform-api
# create services/platform-api/.env with APP_DB_* values matching infra/.env (see .env.example)
uv run alembic upgrade head
uv run alembic -x db_name=sdlc_test upgrade head
uv run pytest
```

## Tests
`tests/test_database.py` (marked `db`): migrations at head; **models match migrations**; runtime
role cannot run DDL; runtime login is `sdlc_app`; downgrade→upgrade round trip; readiness reports
the real database. Health tests cover ready/degraded/live-independent-of-DB.
Result at end of phase: **59 passed**.

## Known limitations
- Local stack only; deployed database (managed, in-region, encrypted, backups) is Stage 8.
- TLS to the database is not enabled locally.
- Docker image build is verified in the final verification step.

## Risk & Controls Note
- **Regulatory/data protection:** no personal data; synthetic data only.
- **Security:** DB port bound to localhost; runtime role has no DDL rights (tested); passwords
  generated randomly into git-ignored `.env` files; `SecretStr` masking.
- **Data residency:** local container only.
- **Controls/approvals:** production DB hosting must be in an approved region with encryption at
  rest, backups and access reviews (Stage 8).
- **Residual risk:** Low.
