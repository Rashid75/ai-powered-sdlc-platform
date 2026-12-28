# Roadmap

Phases 1.1–1.3 were approved one by one. On request, phases 1.4 to 6.10 (plus 7.3) were then
built continuously; each is documented in [implementation/](implementation/README.md) for
review. The order below follows
[ADR-0004](adr/0004-roadmap-resequencing.md).

Legend: ✅ done · 🔄 in review · ⏳ not started

## Stage 1 — Foundation

| Phase | Scope | Status |
|---|---|---|
| 1.1 | Project structure and repository setup | ✅ |
| 1.2 | React application foundation | ✅ |
| 1.3 | FastAPI application foundation | ✅ |
| 1.4 | PostgreSQL, SQLAlchemy and Alembic | ✅ |
| 1.5 | Frontend/backend integration | ✅ |

## Stage 2 — Basic Application

| Phase | Scope | Status |
|---|---|---|
| 2.1 | Project management backend | ✅ |
| 2.2 | Project management frontend | ✅ |
| 2.3 | Requirement management backend (items, sources, stage vs status) | ✅ |
| 2.4 | Requirement workspace frontend | ✅ |
| 2.5 | Templates and policies (basic: mandatory sections, stakeholders, quality threshold) | ✅ |

## Stage 3 — Identity and Collaboration Foundation

Pulled forward so the Requirement Phase MVP works with real users (ADR-0004).

| Phase | Scope | Status |
|---|---|---|
| 3.1 | Users and roles | ✅ |
| 3.2 | Project membership | ✅ |
| 3.3 | Authentication via the organisation IdP (OIDC; MFA enforced by the IdP) | ✅ (code and tests; not yet connected to the organisation IdP) |
| 3.4 | Audit event log (append-only) | ✅ |
| 3.5 | Comments and mentions | ✅ |

## Stage 4 — AI Provider and Model Management

| Phase | Scope | Status |
|---|---|---|
| 4.1 | Provider abstraction | ✅ |
| 4.2 | Provider adapters | ✅ |
| 4.3 | Model registry | ✅ |
| 4.4 | Task-based model selection | ✅ |
| 4.5 | Usage and cost tracking | ✅ |

## Stage 5 — Agent Framework

| Phase | Scope | Status |
|---|---|---|
| 5.1 | Base agent architecture | ✅ |
| 5.2 | Agent registry | ✅ |
| 5.3 | Agent configuration | ✅ |
| 5.4 | Agent execution engine | ✅ |
| 5.5 | Context management | ✅ |
| 5.6 | Tool integration (explicit permissions) | ✅ |
| 5.7 | Agent orchestration (deterministic workflow) | ✅ |
| 5.8 | Logging and evaluation | ✅ |

## Stage 6 — Requirement Phase MVP

Matches the "build first" scope in [requirement-phase.md](product/requirement-phase.md).

| Phase | Scope | Status |
|---|---|---|
| 6.1 | Document upload and extraction (with source provenance) | ✅ |
| 6.2 | Requirement Analyst agent (gaps, ambiguities, assumptions) | ✅ |
| 6.3 | Stakeholder Analyst agent and stakeholder assignment | ✅ |
| 6.4 | Clarification questions, answers and email notifications | ✅ |
| 6.5 | Consolidation and conflict resolution (decision log) | ✅ |
| 6.6 | Requirement Engineer agent (stories, AC, rules, edge cases, NFRs) | ✅ |
| 6.7 | Quality Checker agent | ✅ |
| 6.8 | Role-based review and approval gate | ✅ |
| 6.9 | Versioning and baseline | ✅ |
| 6.10 | Handoff package; delivery tool sync | ✅ handoff; Jira removed 2026-12-20, delivery tool to be chosen |

## Stage 7 — Advanced Requirement Management

| Phase | Scope | Status |
|---|---|---|
| 7.1 | Project knowledge base: current-system documents ✅; existing source code from GitHub only (no code stored) ✅: GitHub App (recommended) and temporary token, background and incremental analysis, code index, webhooks, retention, Requirement Analyst cites code ✅; real-GitHub trial pending egress approval ⏳ ([details](implementation/code-sources.md)) | 🟡 |
| 7.2 | Workshop assistant | ⏳ |
| 7.3 | Traceability matrix | Removed 2026-12-28 |
| 7.4 | Change impact analysis | ⏳ |
| 7.5 | Teams, Confluence and Figma integrations | ⏳ |
| 7.6 | Delivery metrics dashboard | ⏳ |

## Stage 8 — Production and Other SDLC Phases

| Phase | Scope | Status |
|---|---|---|
| 8.1 | Security and governance hardening | ⏳ |
| 8.2 | Comprehensive testing | ⏳ |
| 8.3 | Observability | ⏳ |
| 8.4 | Deployment | ⏳ |
| 8.5 | Solution design agents | ⏳ |
| 8.6 | Development agents | ⏳ |
| 8.7 | QA agents | ⏳ |
| 8.8 | Deployment and maintenance agents | ⏳ |

## Deferred (explicitly out of the MVP)

Meeting transcription, advanced Figma integration, repo-wide impact analysis, greenfield app
generation.
