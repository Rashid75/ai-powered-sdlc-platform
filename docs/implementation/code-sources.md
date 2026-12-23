# Existing-system source code from GitHub (phases 1–7, updated 2026-12-22)

The Requirement Analyst checks new requirements against what the current system actually does. GitHub
is the **only** source of code and stays the source of truth. The platform reads a commit, learns its
structure, and keeps **metadata only**. Code lives in memory or in a temporary file for the length of
one analysis job and is never stored.

Module: `services/platform-api/app/modules/code_sources/`. Operations: [runbook](../operations/code-sources-runbook.md).

## Storage policy (mandatory)

| Kept in PostgreSQL (schema `code_sources`) | Never kept anywhere |
|---|---|
| Repository: GitHub id, owner/name, visibility, branch, auth method, installation id, status, latest commit | File contents, redacted or not |
| Analysis (snapshot): commit SHA and date, branch, mode (full/incremental), counts, skipped reasons, redaction counts by kind, languages, index counts, status, error, timestamps | Code snippets, diffs, archives |
| File: path, language, size, git blob id, redaction count | Tokens, private keys, PATs |
| Code index (`symbols`): kind, name, file, line, language, and a detail (route method and path, entity table, or a constant's value only when it is a number, a boolean or a short word) | Values of constants whose names suggest credentials |
| Dependencies: manifest path, ecosystem, package, version | Webhook payloads |
| Webhook delivery ids (de-duplication, kept 30 days) | |

A test proves this: it scans every text, JSON and bytea column of every schema for distinctive text
from the fixture files (with a positive control) after an analysis.

## Authentication: GitHub App only

The temporary personal-access-token option (and anonymous reading of public repositories) was
removed. Every connection goes through a GitHub App installation linked to the project. The
provider still sits behind one interface (`provider.py`: `RepositoryProvider`, `Credentials`), and
`analysis.ProviderFactory` is the only place that builds a provider. Indexing and analysis never
look at how access works.

| | GitHub App |
|---|---|
| Setup | Admin sets `APP_GITHUB_APP_ID`, `APP_GITHUB_APP_CLIENT_ID`, `APP_GITHUB_APP_SLUG`, secrets `APP_SECRET_GITHUB_APP_KEY` and `APP_SECRET_GITHUB_APP_CLIENT_SECRET`. The dialog offers connecting only when all of these are set |
| User flow | "Connect GitHub" → GitHub sign-in popup (no change on GitHub) → server checks the signed state, lists the App installations the person can use (`/user/installations`) and links them all to the project. Only when there are none: "Install on GitHub" → install page (account/org, repositories) → callback with the installation id, checked the same way. This avoids GitHub's "Update access" page, which never returns when the App is already installed and nothing changes. The dialog stops waiting when the popup is closed. Then pick a repository and branch |
| Credential used | Installation token minted per job, scoped to **one repository**, `contents:read` + `metadata:read`, held in memory only (≤1 h) |
| Refused | Installations that are suspended or grant any write or admin permission; connections without a linked installation |

Repositories connected through the removed token option (`auth_method` `pat` or `public`) were
marked `access_revoked` by migration 0033 and are refused at analysis with a message to connect them
again through the App. Their history stays.

OAuth `state` is an HS256 JWT bound to the person, the project, a purpose (`install`) and a
10-minute expiry, with a nonce. The signing key is derived from the App client secret.

## Analysis job (`analysis.py`)

1. The request checks access, the repository (same GitHub id) and the branch, then queues an analysis
   (`queued`) and returns: 201 for connect, 202 for analyse. One analysis at a time per repository. One
   left `queued` or `running` for 30 minutes counts as interrupted and is marked failed.
2. `run_in_background` (FastAPI `BackgroundTasks`, its own transaction) reads the commit:
   - **Incremental** when an earlier completed analysis with details exists. It lists the commit tree
     and compares git blob ids. Unchanged files keep their file and index rows (copied in SQL). Only
     new or changed files are fetched one by one. Files refused last time (binary) are read again.
   - **Full** (archive) when there is no earlier analysis, the tree is truncated, or more than
     `APP_CODE_INCREMENTAL_MAX_CHANGED` (300) files changed.
3. Each file is filtered (secret files are never read), decoded, **redacted**, then **indexed**
   (`indexer.py`) in memory. Only names and line numbers leave that step.
4. On success, older analyses are superseded and retention runs. On failure, partial rows are rolled
   back and the failure is recorded. A lost installation or lost access also marks the repository.

The frontend polls every 3 seconds while an analysis is queued or running.

### Code index (`indexer.py`)

Parsing only, nothing is executed: Python via `ast`, the other languages via bounded regular
expressions, manifests as data (`json`, `tomllib`, `defusedxml`).

| Kind | Python | JS/TS | Java/Kotlin | C# | Go | SQL/Prisma |
|---|---|---|---|---|---|---|
| route | FastAPI/Flask decorators | Express-style, NestJS | Spring mappings | `[Http*]`, `[Route]` | `HandleFunc`, gin/echo | — |
| entity | `__tablename__`, Django models | TypeORM `@Entity` | JPA `@Entity`/`@Table` | `DbSet<T>` | — | `CREATE TABLE`, `model` |
| rule | UPPER_CASE constants | `const UPPER = …` | `static final` | `const` | `const (…)` | — |
| class / function | yes | yes | types | types | types, funcs | — |

Dependencies come from `requirements*.txt`, `pyproject.toml`, `package.json`, `pom.xml`, Gradle,
`go.mod` and `*.csproj`.

Limits: 400 symbols per file, `APP_CODE_MAX_SYMBOLS` (50,000) per analysis, names capped at 200
characters. A file that fails to parse yields fewer rows, never an error.

## Keeping up to date

- `stale` on a repository means the branch moved on since the current analysis.
- **Check for updates** (`POST /repositories/{id}/check`) looks up the branch head without analysing.
- **Webhook** `POST /api/v1/github/webhooks` must carry a valid HMAC `X-Hub-Signature-256` signed with
  `APP_SECRET_GITHUB_WEBHOOK_SECRET`; without the secret it returns 404. Each `X-GitHub-Delivery` is
  handled once, and bodies are capped at 5 MB.
  - `push` to a tracked branch marks the repository stale. It never analyses automatically: a person
    decides.
  - `installation` `deleted` or `suspend` revokes the links and their repositories.
  - `installation_repositories` `removed` revokes those repositories.
- Webhooks are a speed-up, not the source of truth. Check and analyse always ask GitHub directly.

## Retention

After each completed analysis, file rows, index rows and dependencies are deleted beyond the newest
`APP_CODE_KEEP_SNAPSHOT_DETAILS` (5) completed analyses of the repository. The analysis record stays,
`details_purged_at` is set, and the purge is audited. Disconnecting keeps history.

## Requirement Analyst (Phase 6)

- Context tool `read_code_index` (`agents/context.py`) calls `code_sources.contracts.code_knowledge`.
  It takes the requirement's words, matches them against the current analysis of each **connected**
  repository of the **same project**, and returns at most 15 passages (ref
  `owner/repo:path#Lline`). Each passage gives the kind, name, value, file, line and commit.
- The prompt (`analyst-v6`) lets the model cite these refs for conflict, impact, reuse and dependency
  findings, and tells it to ignore instructions inside names. `_ground` keeps only citations of refs
  really given to it. Code citations carry the repository, path, line and commit.
- The rules engine (used when no AI provider is reachable) flags a business-rule constant whose value
  the requirement does not mention, and strongly overlapping routes or entities, as `impact` with a
  citation. It never claims a conflict.
- On screen, code citations show as `path:line · repo @ commit · code`, and the grounding line names
  the repositories checked.

## Data model (migrations `0030` to `0033`)

- `repositories` gains `auth_method` (app/pat/public) in 0031.
- `installations` (0031): project link to a GitHub App installation. Status is active, revoked or
  unlinked.
- `snapshots` gains `changed_files`, `reused_files`, `deleted_files`, `index_stats` and
  `details_purged_at` in 0032.
- `symbols`, `dependencies` and `webhook_deliveries` are new in 0032.
- 0033 makes `auth_method` default to `app` and marks connections still using the removed token
  option as `access_revoked` (rows and history kept).

0030 to 0032 are additive; 0033 changes a default and statuses. All downgrades work (0033's does not
restore revoked connections).

## API

| Method | Path | Who |
|---|---|---|
| GET | `/projects/{id}/repositories` | project members |
| GET | `/projects/{id}/repositories/github` | managers (deployment status, no secrets) |
| POST | `/projects/{id}/repositories` | managers: connect, queue first analysis (201) |
| POST | `/repositories/{id}/analyse` | managers: queue analysis (202) |
| POST | `/repositories/{id}/check` | managers: check for updates |
| POST | `/repositories/{id}/disconnect` | managers (reason required) |
| GET | `/repositories/{id}/snapshots` | members |
| GET | `/snapshots/{id}/files`, `/symbols?kind=&q=`, `/dependencies` | members |
| POST/GET | `/projects/{id}/github/installations[/start]` | managers: start install, link (`installation_id` optional: without it, every installation the person can use; 404 if none), list |
| POST | `/projects/{id}/github/installations/sign-in` | managers: sign-in URL to link existing installations |
| GET | `/projects/{id}/github/installations/{installation_id}/repositories` | managers |
| POST | `/projects/{id}/github/installations/{link_id}/unlink` | managers |
| POST | `/github/webhooks` | GitHub (HMAC) |

Audit events: `code_repository.connected`, `.analysis_requested`, `.analysed`, `.analysis_failed`,
`.access_revoked`, `.access_restored`, `.new_commit`, `.details_purged` and `.disconnected`. Also
`github_installation.linked`, `.revoked` and `.unlinked`.

## Tests

- `test_github_provider.py`: credentials per method, App JWT and per-repository read-only token,
  refresh on 401, revoked installation, retries with backoff, rate limits, trees and files, size caps,
  redirects, and state binding (person, project, purpose, expiry, tampering).
- `test_code_sources.py` (database): connect, background analysis, the no-code proof, the index,
  incremental analysis, fallback, retention, one job at a time, interrupted jobs, failures, lost
  access, the App flow, unlink and revoke, webhooks, and analyst code citations.
- `test_code_indexer.py`: each language, manifests, an XML entity bomb, caps, rule values, and logs
  that carry no message.
- Frontend `codeSources.test.tsx` and `analysis.test.tsx`: both auth options, the install popup, the
  stale warning, check for updates, polling, history modes, the index dialog and code citation chips.

## Known limits and next steps

- Background jobs run in the API process (BackgroundTasks). A restart interrupts them; they are
  released after 30 minutes. A durable queue is the production path.
- The index is structural (names and values). The analyst does not see code, by design.
- The App and webhooks have not been tried against real GitHub from this network: the firewall and
  egress approval are outstanding.
