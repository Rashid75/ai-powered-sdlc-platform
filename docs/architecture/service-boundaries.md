# Service Boundaries

The platform has **13 logical services**. They start as **modules inside one FastAPI application**
(`services/platform-api`) and are extracted into separate deployments only when justified
([ADR-0002](../adr/0002-modular-monolith-first.md)).

Module folders are created **only in the phase that builds them**. Until then they exist only in
this document.

## Boundary rules

1. **Own your data.** Each module has its own PostgreSQL schema and is the only code that reads or
   writes its tables.
2. **Talk through contracts.** A module may call another module only through that module's
   `contracts.py` — never its models, repository or tables.
3. **No cross-schema foreign keys.** Cross-module references are stored as plain IDs and checked
   through contracts.
4. **No shared business logic.** `core/` and `shared/` hold technical concerns only (config,
   logging, DB session, IDs, actor context) — never business rules.
5. **One external system, one owner.** AI providers are reached only through `ai_providers`;
   Jira/Teams/Confluence only through `integrations`.

Rules 2 and 4 are enforced by an automated import check:
`services/platform-api/tests/test_module_boundaries.py`.

## Modules

| # | Logical service | Module / schema | Owns (data) | Main responsibility | Arrives |
|---|---|---|---|---|---|
| 1 | Project | `projects` | Projects, releases | Project lifecycle and settings | 2.1 |
| 2 | Requirement | `requirements` | Requirements, items (stories, AC, rules, NFRs, constraints, edge cases), source references, versions, baselines | Requirement content, states and versioning | 2.3 |
| 3 | Template & Policy | `policies` | Requirement-type templates, mandatory sections and stakeholders, approval rules, question bank, quality thresholds, AI authority settings | What each requirement type must contain and who must take part | 2.5 |
| 4 | Identity & Access | `identity` | Users, roles, permissions, project membership | Who someone is and what they may do | 3.1–3.3 |
| 5 | Audit & Observability | `audit` | Append-only audit events; later metrics | Complete, tamper-evident record of actions | 3.4 |
| 6 | Stakeholder | `stakeholders` | Stakeholder assignments, questions, answers, comments, conflicts, decisions | Collecting and attributing human input | 3.5, 6.3–6.5 |
| 7 | AI Provider & Model Mgmt | `ai_providers` | Providers, models, capabilities, task routing, limits, usage and cost records | Provider-independent AI access | 4.1–4.5 |
| 8 | Agent Platform | `agents` | Agent definitions, versions, configs, prompt templates, runs, evaluations | Reusable agent framework | 5.1–5.8 |
| 9 | Document Management | `documents` | Uploaded files (metadata), extraction results, page/section provenance | Ingesting BRDs and specs safely | 6.1 |
| 10 | Notification | `notifications` | Notification records, preferences, reminders | Email (later Teams), reminders, escalation | 6.4 |
| 11 | Workflow & Approval | `workflows` | Workflow instances, stage transitions, review assignments, gate evaluations, sign-offs | Deterministic orchestration and approval gates | 6.5, 6.8 |
| 12 | Integration | `integrations` | External links (e.g. REQ ↔ Jira issue), sync jobs and results, connection config (no secrets) | Jira import and idempotent sync; later Confluence, Teams, Figma, GitHub | 6.10 |
| 13 | Knowledge Base | `knowledge` | Project knowledge entries, embeddings (later) | Shared project context for agents | 7.1 |

## Interaction examples

| Scenario | Flow |
|---|---|
| AI analyses a requirement | `workflows` → `agents` (Requirement Analyst) → `ai_providers` → result stored by `requirements` as *suggestions*; questions stored by `stakeholders` |
| Stakeholder answers a question | `stakeholders` records answer (actor from `identity`) → `audit` event → `workflows` re-evaluates stage |
| Approval | `workflows` evaluates gate (asks `requirements`, `stakeholders`, `policies`) → human sign-off with MFA (`identity`) → `requirements` creates baseline → `integrations` syncs Jira |

## Likely first extractions

| Module | Why it would be extracted first |
|---|---|
| `ai_providers` | Single holder of AI credentials; controls cross-border egress and cost |
| `agents` (execution) | Long-running work that needs background workers |
| `integrations` | External API failures and retries should not affect the core API |
| `audit` | High write volume; possible regulatory isolation |
