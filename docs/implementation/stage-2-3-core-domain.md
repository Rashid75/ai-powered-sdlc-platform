# Stages 2–3 — Identity, audit, projects, templates, requirements, collaboration

Covers roadmap phases 2.1–2.5 and 3.1–3.5, plus notifications (part of 6.4) and the
stakeholder/question/decision model used by 6.3–6.5. Backend modules live in
`services/platform-api/app/modules/<module>/` and follow one layout:
`models.py` (tables in the module's own schema), `schemas.py` (API shapes), `repository.py`,
`service.py` (rules + audit), `api.py` (REST), `contracts.py` (the only thing other modules may
import; enforced by `tests/test_module_boundaries.py`).

## Modules

### identity (3.1–3.3)
- Users (unique case-insensitive email via `lower(email)` index), global roles, project
  memberships with project roles.
- RBAC in `identity/permissions.py`: permissions are derived from global roles plus the
  caller's roles **in the project concerned**. Editors (product owner, business analyst,
  project manager) create, edit, analyse, confirm and record decisions; subject-matter roles
  (stakeholder, operations, data owner, security, compliance, architect, tech lead, QA) may
  confirm items; `requirement.approve` marks roles that may ever sign off (the template
  decides which role is needed, and MFA is required); `integration.manage` belongs to
  project manager and product owner; `ai.configure` / `template.manage` to administrators.
  **Maker-checker on AI output (decided 2026-12-16):** the person who started an AI run
  cannot confirm the items it suggested (`requirements.service.confirm_items` returns 403;
  the whole request is refused, nothing is confirmed). AI items are created under the
  requester's identity, so `items.created_by` identifies them; no schema change was needed.
  The requester may still edit or reject those items, and other editors or subject-matter
  roles confirm them. Approval keeps its own maker-checker (the owner never signs off).
  Items a person typed in or accepted from a document are drafts they own and are not
  covered by this rule.
- Authentication modes:
  - `local` (dev/test only — refused by config validation in any other `APP_ENV`):
    `X-Dev-User: <email of a seeded synthetic user>`, `X-Dev-MFA: true|false`.
  - `oidc`: bearer JWT verified against the IdP JWKS (issuer, audience, algorithms allow-list);
    MFA is read from the `amr` claim. Not yet tested against the organisation's IdP.
- `GET /auth/config` tells the frontend which mode is active (lists demo users only in local).

### audit (3.4)
- Append-only `audit.events`: UPDATE/DELETE revoked from the app role **and** blocked by a
  trigger; each event stores the hash of the previous one (hash chain).
- `GET /audit/events`, `GET /audit/verify` (recomputes the chain) for `audit.view`.
- Every state-changing service call records an event (actor, action, entity, project,
  summary, changes/metadata). Bound SQL parameters are hidden from DB error logs
  (`hide_parameters=True`).

### projects (2.1)
- Key (2–10 uppercase), name, description, `data_classification`
  (public/internal/confidential/restricted — drives which AI providers may see content),
  owner, status, archive. Members managed via `POST/PUT/DELETE /projects/{id}/members`.

### policies — templates (2.5)
- Versioned templates: mandatory sections, mandatory stakeholder roles, approval roles,
  question bank, minimum quality score, and **AI authority flags** (`AIAuthority`, defaults:
  AI may suggest stakeholders, draft questions and generate drafts; it may **not** send
  questions without review, auto-assign reviewers, or move stages).
- A new version deactivates older ones; requirements keep the version they started with.
- Six seeded templates (migration `0006`): payment workflow (min 85, approvers PO +
  compliance + security), new feature (80), API integration (80), regulatory change (90),
  UI enhancement (75), bug fix (70). Migration `0035` retired payment workflow and regulatory
  change: they cannot be chosen any more, and requirements that use them keep them.

### requirements (2.3)
- `Requirement` (key `<PROJECT>-REQ-NNN`, stage vs status kept separate, version label,
  lock flag, completeness), `RequirementItem` (typed bodies per item type; keys BR/US/AC/NFR/
  CON/EC/AS/FR numbered per type), `ItemSource` (provenance), `Finding`, `RequirementVersion`
  (snapshot + SHA-256 content hash), `TraceLink`, `QualityReport`.
- Confirmation states: `draft`, `ai_suggestion`, `stakeholder_confirmed`, `approved`,
  `rejected`. AI output always lands as `ai_suggestion`. Editing a confirmed item resets it to
  `draft`.
- Versioning: first approval creates baseline **1.0** and locks; `POST /changes` starts a new
  minor version and unlocks; approved items revert to `stakeholder_confirmed`.
- Compare versions. Exports are their own module: see
  [exports.md](exports.md).

### notifications (part of 6.4)
- In-app notifications with optional e-mail. `APP_EMAIL_MODE=off|console|smtp`. Console mode
  logs only the recipient **domain** and the subject; SMTP sends only the title and a link
  (no requirement content in e-mail). STARTTLS required. Dedupe key prevents duplicates.

### stakeholders (3.5, 6.3–6.5)
- Assignments (suggested → confirmed), clarification questions (`Q-NN`, draft → open →
  answered → closed), answers, conflicts, decisions (`D-NN`, `decision.record` permission),
  comments with @mentions (members only, author-only edit/delete, soft delete).
- Reminders and escalation (`POST /admin/questions/run-reminders`; interval and threshold in
  config).

## Database migrations
| Revision | Schema | Change |
|---|---|---|
| `0002_identity` | `identity` | users, project_members; `uq_users_email_lower` on `lower(email)` |
| `0003_audit` | `audit` | events (append-only, trigger, hash chain) |
| `0004_projects` | `projects` | projects |
| `0005_policies` | `policies` | templates (unique code+version, JSONB sections/question bank/AI authority) |
| `0006_seed_templates` | `policies` | six reference templates (reference data, not demo data) |
| `0007_requirements` | `requirements` | requirements, items, item_sources, findings, versions, trace_links, quality_reports |
| `0008_notifications` | `notifications` | notifications (partial unique dedupe index) |
| `0009_stakeholders` | `stakeholders` | assignments, questions, answers, conflicts, decisions, comments |

## Tests
`test_identity.py`, `test_projects.py`, `test_policies.py`, `test_requirements.py`,
`test_stakeholders.py`, `test_module_boundaries.py`, `test_database.py` (includes
`test_models_match_migrations`). Each request in tests runs in its own savepoint so a failed
request cannot poison the next one.

## Fixes made during this stage
- Email index was created on the literal string `'email'` instead of the column; corrected in
  the model and migration `0002`.
- Project key normalisation ordering (422 vs 409) — fixed with a `BeforeValidator`.
- Item numbering was shared across item types — fixed with per-type key allocation.

## Risk & Controls Note
- **Regulatory/data protection (PDPL, UAE PDPL, Bahrain PDPL):** user records hold name,
  e-mail and job title only. Demo data uses the reserved `example.test` domain. Requirement
  text may contain business-confidential content; users are told not to paste customer data.
- **Security (SAMA CSF):** RBAC on every endpoint; least-privilege DB roles; append-only,
  hash-chained audit; local sign-in impossible outside local/test.
- **Data residency:** all data in the single PostgreSQL instance; production must run in an
  approved in-region environment.
- **Required controls/approvals:** OIDC integration with the organisation IdP (MFA enforced
  there); periodic access reviews of project memberships; audit chain verification scheduled.
- **Residual risk:** Medium until OIDC is connected and access reviews are operating.
