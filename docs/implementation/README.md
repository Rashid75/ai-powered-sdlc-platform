# Implementation Log

One file per phase (or group of phases), written as the work is done, so the whole build can be
reviewed afterwards. Each file records: what was built, files, design decisions, database
migrations, API endpoints, tests, how to verify, known limitations, and a Risk & Controls Note.

| Phase(s) | File | Migration(s) |
|---|---|---|
| 1.1 Repository structure | [phase-1.1-1.3-foundation.md](phase-1.1-1.3-foundation.md) | — |
| 1.2 React foundation | [phase-1.1-1.3-foundation.md](phase-1.1-1.3-foundation.md) | — |
| 1.3 FastAPI foundation | [phase-1.1-1.3-foundation.md](phase-1.1-1.3-foundation.md) | — |
| 1.4 PostgreSQL, SQLAlchemy, Alembic, Docker | [phase-1.4-database.md](phase-1.4-database.md) | `0001_baseline` |
| 1.5 Frontend/backend integration | [phase-1.5-integration.md](phase-1.5-integration.md) | — |
| 2.1–2.5, 3.1–3.5 Identity, audit, projects, templates, requirements, collaboration | [stage-2-3-core-domain.md](stage-2-3-core-domain.md) | `0002`–`0009` |
| 4.1–4.5, 5.1–5.8 AI providers and agents | [stage-4-5-ai-and-agents.md](stage-4-5-ai-and-agents.md) | `0010`–`0012` |
| 6.1–6.10, 7.3 Requirement Phase MVP, traceability, frontend | [stage-6-7-requirement-mvp.md](stage-6-7-requirement-mvp.md) | `0013`–`0016` |
| Business requirement phase, one screen per stage (mocks 03–25) | [stage-8-business-requirement-screens.md](stage-8-business-requirement-screens.md) | `0017`–`0019` |

Full list of revisions: [migrations.md](migrations.md).

## Migration rules (apply to every phase)

1. **Every database change ships as an Alembic migration** in
   `services/platform-api/alembic/versions/`, numbered `NNNN_<slug>.py`.
2. Every migration has a working `downgrade()`. The test suite migrates **down to base and back
   up to head** on every run.
3. `tests/test_database.py::test_models_match_migrations` fails if any SQLAlchemy model differs
   from the migrated schema (a model change without a migration).
4. Migrations run with the **migration login** (`sdlc_migrator`, schema owner). The API runs with
   `sdlc_app`, which can read/write rows but cannot create, alter or drop anything.
5. Reference/seed data that the product needs (e.g. default templates) is inserted by migrations.
   Demo data (synthetic users and projects) is loaded only by the local seed script, never by a
   migration.
