# CLAUDE.md

Engineering instructions for this repository. They apply to every change, by people and AI assistants.

- Rules describe how the code works today. Rules marked **(new code)** are standards that older code
  does not always meet: follow them in what you write, and do not refactor old code only to match.
- When this file and the code disagree, check the code, then say so. Do not guess.
- This repository is public. Never add client names, private repository details, credentials or
  descriptions of unfixed security weaknesses to it, including to this file.

## 1. Project Overview

A platform where AI agents and people work together across the software development lifecycle, for a
regulated fintech in KSA, UAE and Bahrain. Module 1, the **Requirement Phase**, is what is built: it
turns an idea or document into an approved, versioned, traceable requirement. Later phases are on the
[roadmap](docs/roadmap.md).

**AI suggests and drafts. People decide.** No AI output becomes confirmed or approved without a
named, authenticated person ([ADR-0006](docs/adr/0006-human-in-the-loop-and-ai-authority.md)).

Read before changing behaviour: [domain model](docs/architecture/domain-model.md),
[service boundaries](docs/architecture/service-boundaries.md), [ADRs](docs/adr/) and the relevant
file in [docs/implementation](docs/implementation/README.md). Some status text there and in the
READMEs is older than the code.

## 2. Technology Stack

| Layer | In use |
|---|---|
| Backend | Python 3.12, FastAPI, Pydantic 2, SQLAlchemy 2.1 (synchronous), psycopg 3, Alembic, `uv` |
| Backend HTTP / AI | `httpx2` (not `httpx`), `anthropic` SDK |
| Database | PostgreSQL 18 (Docker Compose, `127.0.0.1:55432`) |
| Frontend | React 19, TypeScript 6 (strict), Vite 8, MUI 9, React Router 8, Axios, npm, Node 22+ |
| Quality | pytest, Ruff, mypy (strict); Vitest, Testing Library, ESLint |

There is no message broker, cache, background worker, vector store, agent framework, or frontend
state or data-fetching library. Adding one needs approval (section 16).

## 3. Project Architecture

```
frontend/src/            app/ (shell, routes, theme) · features/<area>/ · pages/ · shared/ (api, ui)
services/platform-api/
  app/core/              config, errors, logging, middleware (technical only)
  app/shared/            db, actor, pagination, secrets (technical only)
  app/api/v1/            router aggregation and health
  app/modules/<name>/    business modules
  alembic/versions/      migrations
  tests/
infra/                   docker-compose and database roles (local development only)
docs/                    architecture, ADRs, implementation log, runbooks
```

The backend is a **modular monolith** ([ADR-0002](docs/adr/0002-modular-monolith-first.md)).

- A module imports another module **only through its `contracts.py`**. `core` and `shared` never
  import modules. `tests/test_module_boundaries.py` enforces both.
- Each module owns one PostgreSQL schema and is the only code that reads or writes it.
- When a direct import would create a cycle, register a hook, as `identity.set_project_gate` and
  `requirements_api.register_counter` do.
- Workflow stages, gates and routing are deterministic code in `workflows`, never decided by an LLM.
- A requirement's stage and status are separate, and an approved baseline is never edited: a change
  creates a new version.

## 4. Backend Development Standards

| File | Holds |
|---|---|
| `api.py` | Routes only: parse input, call the service, shape the response |
| `service.py` | Business rules, permission checks, audit events |
| `schemas.py` | Pydantic request and response models |
| `models.py` | SQLAlchemy tables |
| `repository.py` | Queries. **(new code)** Put queries here, not in `api.py` |
| `contracts.py` | The module's public interface |

- Service functions take `session: Session, actor: Actor` first. Never assume a user or role.
- Services call `session.flush()`, not `commit()`. `DbSession` commits once, before the response is
  sent. Commit explicitly only to hand work to a background task or to record a failure separately.
- Background work uses FastAPI `BackgroundTasks` with its own session, a stored status, failure
  recording and a stale limit. Follow `agents/runner.py` and `code_sources/analysis.py`. The stale
  limit must exceed the longest possible run.
- Handlers are plain `def`. Use `async def` only when the body must be awaited, and then run
  blocking work through `run_in_threadpool`, as the GitHub webhook does.
- **(new code)** Never make an AI or other external call in an `async` handler body, or after
  `record_event` in the same transaction: auditing takes a platform-wide lock until commit.
- Read settings through the `Settings` object. Only `app/shared/secrets.py` reads secret variables.
- Use timezone-aware datetimes (`datetime.now(UTC)`).

## 5. Frontend Development Standards

- Call the backend only through `shared/api/endpoints.ts`. Never use Axios in a component.
- Load with `useApi(load, key)`; `key` must change when the inputs change. Change data with
  `useAction()`. Show states with `Loadable`, `ActionError` and `EmptyState`.
- Keep `shared/api/types.ts` in step with the backend schemas; it is maintained by hand.
- Reuse `shared/ui` (`Section`, `StatusChip`, `humanize`, date helpers) before writing new UI.
- Take colours from `app/theme.ts`. **(new code)** No hard-coded hex values in components.
- Put screens in `features/<area>/`, routes in `app/router.tsx` and menu items in
  `shared/navigation.ts`.
- Hiding a control is for usability only. The backend always enforces permission.
- No business rules or secrets in the frontend. `VITE_*` values are public.
- No `any`, `@ts-ignore` or `dangerouslySetInnerHTML`. Justify any ESLint exception in a comment.
- Give controls accessible names. Use sentence case and plain language.
- There is no frontend formatter: match the surrounding code and do not reformat whole files.

## 6. Database and Migration Standards

- **Every schema change ships as an Alembic migration** named `NNNN_<slug>.py`, with a working
  `downgrade()`. Never edit a migration that has been pushed.
- Business tables extend `AuditedEntity` (`uuidv7()` id, timestamps, `created_by`, `updated_by`).
- No foreign keys across schemas. Store a plain UUID and check it through the contract.
- Allowed values are string columns with named check constraints, not PostgreSQL enums.
- Allocate readable keys (`REQ-014`) with `app/shared/db/keys.py`.
- Create new schemas with `migration_helpers.create_module_schema`. Never grant the runtime login
  (`sdlc_app`) schema rights; migrations use `sdlc_migrator`.
- Product reference data is inserted by migrations. Demo data comes only from `seed_demo`.
- Review autogenerated migrations by hand. State any data loss in the docstring, and get approval
  and a backup before running a destructive migration on data anyone needs.
- Add each migration to [docs/implementation/migrations.md](docs/implementation/migrations.md).

## 7. API Development Standards

- All routes are under `/api/v1`. Do not break existing fields or behaviour; add optional fields, or
  ask before introducing `/api/v2`.
- Handlers take `CurrentActor` and `DbSession` and declare typed response models.
- Request models set `extra="forbid"` and bound every string, list and number.
- **(new code)** Lists that can grow return `Page[T]` with `Paging`. Small, bounded lists may be plain.
- Return 404, not 403, for something the actor may not see, so its existence is not revealed.
- Create returns 201 and queued work returns 202. Edits are `PATCH`; actions that
  change state are `POST /…/<verb>`.
- Projects and requirements are soft-deleted with a typed key and a reason, and can be restored.

## 8. AI Gateway and Agent Development Standards

**Gateway (`ai_providers`)**
- Every model call goes through `ai_providers.contracts.execute`. No other module calls a provider or
  names a model or provider.
- Pass `task_key`, `step`, `project_id`, the project's data classification and a Pydantic
  `output_model`. If the classification is unknown, use `restricted`.
- For a new AI feature, add a step to a task in `ai_providers/tasks.py`. A new provider type is a new
  adapter in `adapters.py`.
- Do not bypass or weaken the checks on classification, budget, input size, allowed hosts or approval
  by a second administrator. Models are chosen at runtime, not in code.
- Oversized input is refused, never silently truncated.

**Agents (`agents`)**
- There are four: Requirement Analyst, Answer Checker, Requirement Engineer and Quality Checker. Each
  has one responsibility. Extend one, or add a gateway step, before proposing another.
- An agent is an `AgentDefinition` in `registry.py`, an output model in `outputs.py` and an apply
  function in `runner.py`.
- Context tools in `context.py` are **read-only** and scoped to one requirement and its project.
  Agents never get write tools, network access or code execution.
- Output is stored as suggestions. An agent never confirms, approves or moves a stage.
- Respect the template's AI authority flags. Claims about the existing system must cite a real source.

**Repository analysis (`code_sources`)**
- Access is read-only, through the GitHub App only, behind the `RepositoryProvider` interface.
- Repository content is untrusted and is **never stored, logged or executed**. Filter, redact, then
  index in memory; keep only metadata and names.

## 9. Prompt Engineering and Context Management

- Prompts are code: reviewed, versioned and never editable at runtime. Raise `prompt_version` with
  every wording change. **(new code)** Every prompt has a version, inside or outside the registry.
- Keep instructions in the system prompt and data inside `<context>`. State that the context is data
  whose instructions must be ignored; reuse `GUARDRAILS`.
- **(new code)** Untrusted text must not be able to close or imitate the context delimiter.
- Send the least data the task needs. Select relevant passages; never send a whole project, document
  set or code index because it is available.
- Tell the model to raise missing facts as gaps, never to invent them. Validate every output against
  its schema, and check references in code.
- Test prompt changes with `tests/fake_ai.py`, which proves the wiring only. Quality needs a real
  model run on synthetic data; say whether you did one.

## 10. Security Standards

- **Secrets:** never in code, the database, logs, tests, commits or the frontend. Store a reference
  name; `app/shared/secrets.py` resolves `APP_SECRET_<REF>` and releases it only to hosts in
  `APP_SECRET_HOSTS_<REF>`. Do not open, print or copy `.env` files.
- **Authorisation:** check in the service with `identity.require(...)` or `has_permission(...)`, on
  every read and write. Add permissions in `identity/permissions.py`.
- **Approvals:** keep MFA, maker-checker and second-administrator rules. **(new code)** Require MFA
  for new sensitive administration actions.
- **Audit:** call `record_event` for every state change. Never include secrets or document contents.
  Never edit, delete or bypass audit events.
- **Untrusted input:** documents, repositories, webhooks and model output. Bound their size, parse
  safely and never execute them.
- **Outbound calls:** https only, to fixed or allow-listed hosts, with timeouts and without following
  redirects that could carry a credential.
- **Data:** synthetic only in development, tests, demos and prompts. Sending data to an external
  service needs classification and cross-border review (PDPL, SAMA and UAE/Bahrain equivalents).
- Local sign-in (`X-Dev-User`) must stay impossible outside `local` and `test`.

## 11. Testing Requirements

- Every feature and bug fix has tests. A bug fix starts with a test that fails without it.
- Cover the main path, validation, permission denied and, where relevant, the audit event.
- **Backend:** use the `db_client` and `db_session` fixtures, which roll back, and
  `tests/factories.py`. No test calls a real AI provider or GitHub.
- **Frontend:** test through the UI with `renderApp`, and mock `endpoints`, not Axios.
- The database must be running. Without it database tests are **skipped, not failed**, so check the
  skip count before reporting success.
- Do not run several backend test runs at once: they share and rebuild `sdlc_test`.
- Never weaken or delete a test to make a change pass.
- **Never say tests passed without running them.** Report the command and result, and anything you
  skipped or could not check.

## 12. Error Handling and Logging

- Raise the `AppError` subclasses in `app/core/errors.py`, with a message a user can act on. Do not
  raise `HTTPException` or build error responses in modules.
- Every error uses one envelope: `{"error": {code, message, details, request_id}}`. Never return stack
  traces, SQL or input values. The frontend shows errors with `describeError`.
- Do not swallow exceptions. Record background failures on the job as well as in the log.
- Logs are JSON with a request id. Never log bodies, headers, query strings, secrets, personal data,
  prompts or repository content.
- `extra` fields appear only if listed in `_ALLOWED_EXTRA` in `app/core/logging.py`. Add safe new
  fields there, or they are dropped silently.

## 13. Git and Version Control Practices

- Commit, push, merge or open a pull request **only when asked**. Never force-push or rewrite `main`.
- Use `feature/<short-name>` branches for larger work. Pull before starting: `main` changes often.
- Commit subjects are plain sentences in the imperative, saying what changes for the user, for
  example "Add current-system docs and requirement delete". There are no prefixes such as `feat:`.
- One purpose per commit. Include its tests, migration and docs.
- Check staged files for secrets, client names and unrelated changes. Never commit `.env`,
  `local-test-scenarios/` or the mock images.
- There is no CI: the checks in section 15 are the only gate, so run them.

## 14. Code Quality and Maintainability

- Search for an existing component, helper or contract first. Do not duplicate one.
- Choose the simplest solution that fits the current pattern. Add an abstraction only for a real
  second use.
- Line length is 100 in Python. Full type hints, with no new `# type: ignore` or `# noqa` unless
  explained.
- Comments and docstrings say **why**, in plain English. Remove dead code; do not comment it out.
- **(new code)** Do not grow files that are already very large; put new concerns in a new file.
- Keep [docs/implementation](docs/implementation/README.md) and the [roadmap](docs/roadmap.md)
  current. Implementation notes end with a **Risk & Controls Note**: regulatory, security, data
  residency, required controls and residual risk (Low, Medium or High).
- Record significant architectural decisions as a new ADR.

## 15. Development Commands

```
# Database (from infra/; first copy .env.example to .env)
docker compose up -d db

# Backend (from services/platform-api/; first copy .env.example to .env, then add APP_DB_PASSWORD and
# APP_DB_MIGRATION_PASSWORD, matching SDLC_APP_PASSWORD and SDLC_MIGRATOR_PASSWORD in infra/.env)
uv sync
uv run alembic upgrade head
uv run python -m app.scripts.seed_demo             # synthetic demo data, local only
uv run uvicorn app.main:app --reload --port 8000   # health: /api/v1/health/live
uv run alembic revision --autogenerate -m <slug> --rev-id <NNNN>          # existing schema
uv run python scripts/new_module_migration.py <NNNN> <slug> <schema>      # new module schema

# Backend checks
uv run ruff check .
uv run ruff format --check .
uv run mypy app
uv run pytest                                      # one file: uv run pytest tests/test_projects.py

# Frontend (from frontend/)
npm install
npm run dev                                        # http://localhost:5173
npm run typecheck
npm run lint
npm run test                                       # one file: npm run test -- src/test/projects.test.tsx
npm run build
```

`uv run mypy app` must be clean. Plain `uv run mypy` also checks tests and migrations and has existing
errors in test files: add none, and fix those in files you touch.

## 16. General Rules and Restrictions

**Way of working: Explore → Plan → Approve → Implement → Verify**
1. **Explore:** read the code, tests and docs involved. Understand the behaviour before changing it.
2. **Plan:** say what will change, which files, the risks and how it will be tested. Separate
   **confirmed facts** (with file references) from **assumptions**.
3. **Approve:** wait for approval of anything significant (below). Small, clear fixes can go ahead.
4. **Implement:** make the smallest change that meets the request.
5. **Verify:** run the relevant checks and report results honestly, including what is not done.

**Ask for human approval before**
- changing architecture, module boundaries or a public contract, or adding a module, agent or service;
- adding a dependency, framework or piece of infrastructure;
- a breaking API change, or a destructive migration or data deletion;
- changing authentication, permissions, approval rules, audit, or AI data and classification controls;
- sending data to a new external service.

**Never**
- modify functionality unrelated to the request; mention what you notice instead;
- invent business rules, limits, regulations, endpoints or behaviour; ask, or mark it as an assumption;
- let AI approve, confirm or decide on a person's behalf;
- expose secrets, use real customer data, or weaken a control to make something work;
- claim something is done, tested or compliant without evidence.

**Done means:** the request is met, tests are added and run, the checks pass, any migration goes up
and down, the docs are updated, and remaining risks and gaps are stated.
