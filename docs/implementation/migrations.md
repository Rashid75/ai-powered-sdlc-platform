# Database migration catalogue

All schema changes are Alembic revisions in `services/platform-api/alembic/versions/`, run with
the `sdlc_migrator` login. Each has a `downgrade()`; the test suite migrates base → head on every
run and `test_models_match_migrations` fails on any model/migration drift.

| Revision | Schema | Purpose | Doc |
|---|---|---|---|
| `0001_baseline` | `platform_meta` | Alembic history only | [1.4](phase-1.4-database.md) |
| `0002_identity` | `identity` | users, project members | [2–3](stage-2-3-core-domain.md) |
| `0003_audit` | `audit` | append-only hash-chained events | [2–3](stage-2-3-core-domain.md) |
| `0004_projects` | `projects` | projects | [2–3](stage-2-3-core-domain.md) |
| `0005_policies` | `policies` | versioned templates | [2–3](stage-2-3-core-domain.md) |
| `0006_seed_templates` | `policies` | six reference templates | [2–3](stage-2-3-core-domain.md) |
| `0007_requirements` | `requirements` | requirements, items, sources, findings, versions, trace links, quality | [2–3](stage-2-3-core-domain.md) |
| `0008_notifications` | `notifications` | notifications | [2–3](stage-2-3-core-domain.md) |
| `0009_stakeholders` | `stakeholders` | assignments, questions, answers, conflicts, decisions, comments | [2–3](stage-2-3-core-domain.md) |
| `0010_ai_providers` | `ai_providers` | providers, models, routes, usage, budgets | [4–5](stage-4-5-ai-and-agents.md) |
| `0011_agents` | `agents` | agent configs, runs, evaluations | [4–5](stage-4-5-ai-and-agents.md) |
| `0012_seed_local_ai` | `ai_providers` | local heuristic provider and routes (removed by 0034) | [4–5](stage-4-5-ai-and-agents.md) |
| `0013_documents` | `documents` | documents, blobs, statements | [6](stage-6-7-requirement-mvp.md) |
| `0014_workflows` | `workflows` | transitions, reviews, handoffs | [6](stage-6-7-requirement-mvp.md) |
| `0015_integrations` | `integrations` | Jira connections, external links, sync jobs (removed by 0025) | [6](stage-6-7-requirement-mvp.md) |
| `0016_finding_title` | `requirements` | findings.title for the AI analysis screen | [6](stage-6-7-requirement-mvp.md) |
| `0017_simplify_stakeholder_roles` | `policies` | templates v+1 with business-requirement-phase roles only | [8](stage-8-business-requirement-screens.md) |
| `0018_review_rounds` | `workflows` | reviews.kind (review / signoff), reviews.checklist | [8](stage-8-business-requirement-screens.md) |
| `0019_ai_change_requests` | `ai_providers` | change_requests (four-eyes approval of risky AI settings) | [8](stage-8-business-requirement-screens.md) |
| `0020_question_final_answer` | `stakeholders` | questions.final_draft_* (AI draft, reviewer edits) and final_answer (confirmed by the requirement owner); comments may target an answer | [8](stage-8-business-requirement-screens.md) |
| `0021_answer_help_and_reopen_history` | `stakeholders` | answers.ai_assisted ("Help me write with AI"); question_reopens (who reopened a question, when and why; replaces "Reopened:" comments) | [8](stage-8-business-requirement-screens.md) |
| `0022_question_confirmer` | `stakeholders` | questions.confirmer_id (the reviewer who raised a question confirms its final answer) | [8](stage-8-business-requirement-screens.md) |
| `0026_project_delete` | `projects` | status 'deleted' plus deleted_at, deleted_by, delete_reason (soft delete; downgrade turns deleted projects into archived) | [8](stage-8-business-requirement-screens.md) |
| `0027_existing_system_findings` | `requirements` | finding kinds conflict, duplicate, impact, reuse, dependency, decision; `findings.citations` JSONB (downgrade deletes findings of the new kinds) | [4-5](stage-4-5-ai-and-agents.md) |
| `0028_project_documents` | `documents` | requirement_id nullable on documents and statements (project-level "Current system" documents); partial unique index (project_id, sha256) where requirement_id is null (downgrade deletes project documents) | [4-5](stage-4-5-ai-and-agents.md) |
| `0029_requirement_delete` | `requirements` | soft delete: deleted_at, deleted_by, delete_reason on requirements (downgrade brings deleted requirements back) | [8](stage-8-business-requirement-screens.md) |
| `0030_code_sources` | `code_sources` (new) | GitHub repositories connected to projects, their analyses per commit and the metadata of analysed files; no code is stored (downgrade drops the schema) | [code sources](code-sources.md) |
| `0031_github_app_installations` | `code_sources` | repositories.auth_method (app/pat/public, backfilled), new `installations` table linking GitHub App installations to projects (downgrade drops both) | [code sources](code-sources.md) |
| `0032_code_index` | `code_sources` | incremental-analysis counts, index counts and retention marker on snapshots; new `symbols` (code index: names with file and line, no code), `dependencies` and `webhook_deliveries` tables (downgrade drops them) | [code sources](code-sources.md) |
| `0033_github_app_only` | `code_sources` | GitHub App only: `repositories.auth_method` defaults to `app`; connections still using the removed token option are marked `access_revoked` (downgrade restores the default only) | [code sources](code-sources.md) |
| `0034_ai_task_models` | `ai_providers`, `agents` | routes merged into five tasks with fallback, limits and retries (a task keeps its model only if all its steps shared it); usage becomes the execution log (step, agent, provider, attempt, fallback, execution id); unknown prices and costs NULL; model capabilities; connection test result; Gemini gets its own provider type; the offline engine is deleted (downgrade restores it and gives it every step without a model) | [4-5](stage-4-5-ai-and-agents.md) |
| `0035_retire_two_templates` | `policies` | the payment / payroll and regulatory change templates are no longer active; rows stay for requirements that use them (downgrade activates the newest version of each) | [2-3](stage-2-3-core-domain.md) |
| `0036_question_notification_links` | `notifications` | links of notifications about a question open that question instead of the list (downgrade restores the list links) | [8](stage-8-business-requirement-screens.md) |

Apply: `uv run alembic upgrade head` (dev DB) — the test DB is migrated by the test fixture.
New module: `uv run python scripts/new_module_migration.py <NNNN> <slug> <schema>`.
Note: `0002_identity` was edited in place during development (email index fix) — acceptable
only because no shared environment had run it; after the first shared deployment, fixes must be
new revisions.
