# AI-Powered SDLC Platform

An enterprise platform where specialised AI agents and people work together across the
software development lifecycle — starting with **Requirement Engineering**.

> **AI suggests and drafts. People decide.**
> No AI output becomes an approved requirement, design, code change or test without a named,
> authenticated human approving it.

## Status

| Item | Value |
|---|---|
| Current stage | Stage 6 — Requirement Phase MVP — built, awaiting review |
| Implementation log | [docs/implementation/](docs/implementation/README.md) (one file per stage, with migrations and Risk & Controls Notes) |
| Next | Review of Stages 1.4–6.10, then Stage 7 / 8 (security hardening, deployment) |

See [docs/roadmap.md](docs/roadmap.md) for the full plan.

## What this platform does (target state)

1. **Requirement Phase (Module 1):** turns a vague idea or an uploaded BRD into an approved,
   versioned, traceable baseline — through AI analysis, stakeholder clarification, consolidation,
   generation of stories / acceptance criteria / rules / NFRs, multi-role review and approval.
2. **Later modules:** solution design, development, testing, deployment and maintenance — each
   consuming the approved output of the previous phase.

Details: [docs/product/vision.md](docs/product/vision.md) ·
[docs/product/requirement-phase.md](docs/product/requirement-phase.md)

## Repository layout

```
ai-sdlc-platform/
├── docs/
│   ├── roadmap.md            # Stages and phases, with status
│   ├── product/              # What we are building and why
│   ├── architecture/         # How it is built (living documents)
│   └── adr/                  # Architecture Decision Records (why we chose what we chose)
├── frontend/                 # React + TypeScript + Vite + MUI web app
└── services/                 # Backend services (FastAPI)
    └── platform-api/         # Modular monolith (all logical service modules)
```

## Technology

| Layer | Technology |
|---|---|
| Frontend | React, TypeScript, Vite, Material UI, React Router, Axios |
| Backend | Python, FastAPI, Pydantic, SQLAlchemy 2.x, Alembic, Pytest |
| Database | PostgreSQL |
| Infrastructure | Docker, Docker Compose |

Further infrastructure (Redis, background workers, object storage, vector search, Kubernetes) is
introduced **only when a phase justifies it** — see
[ADR-0002](docs/adr/0002-modular-monolith-first.md).

## Key documents

| Document | Purpose |
|---|---|
| [Architecture overview](docs/architecture/overview.md) | Layers, request flow, evolution path |
| [Service boundaries](docs/architecture/service-boundaries.md) | The 13 logical services and what each owns |
| [Domain model](docs/architecture/domain-model.md) | Core concepts and rules (provenance, stages, baselines) |
| [Configuration](docs/architecture/configuration.md) | Config and secrets strategy |
| [ADRs](docs/adr/) | Recorded architectural decisions |

## Getting started

Prerequisites: Node.js 22+, npm, [uv](https://docs.astral.sh/uv/), Docker.

Database and demo data (synthetic only, local only):

```
cd infra
copy .env.example .env             # set your own local passwords
docker compose up -d db
cd ..\services\platform-api        # create .env from .env.example (APP_DB_* matching infra/.env)
uv run alembic upgrade head
uv run python -m app.scripts.seed_demo
```

Open http://localhost:5173, pick a demo user in the top-right menu (e.g. *Bilal Analyst*), open
project **CBP** and create a requirement. Switch to *Omar Owner*, *Carla Compliance* or
*Sam Secure* to confirm items and sign off. AI assistants need a model: an administrator
adds a provider under **AI providers** (see
[setting up a provider](docs/implementation/stage-4-5-ai-and-agents.md#setting-up-a-provider)). Until
then the AI steps show an error and nothing is sent to an external AI service.

```
cd frontend
npm install
npm run dev        # http://localhost:5173
npm run test       # automated tests
```

Backend (needs [uv](https://docs.astral.sh/uv/)):

```
cd services/platform-api
uv sync
uv run uvicorn app.main:app --reload --port 8000   # http://localhost:8000/api/v1/health/live
uv run pytest
```

Full command lists: [frontend/README.md](frontend/README.md) ·
[services/platform-api/README.md](services/platform-api/README.md).

## Working agreement

- Phases 1.1–1.3 were approved one at a time; 1.4–6.10 were then built continuously on request
  and are documented for review in `docs/implementation/`.
- Every phase updates this README and the relevant docs.
- Only synthetic data is used in development and tests. Never real customer or production data.
- Secrets are never committed (see [configuration](docs/architecture/configuration.md)).

## Compliance context

The platform is built for a regulated fintech operating in KSA, UAE and Bahrain. Design decisions
assume PDPL, SDAIA guidance, the SAMA Cybersecurity Framework and equivalent UAE/Bahrain rules.
Referenced standards (ISO/IEC 42001, 23894, 27001, ISO/IEC/IEEE 29148, NIST AI RMF, OWASP Top 10
for LLM Applications) are **design references, not certification claims**.
