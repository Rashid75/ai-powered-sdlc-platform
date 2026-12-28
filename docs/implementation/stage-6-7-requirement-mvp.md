# Stage 6 (+7.3) — Requirement Phase MVP

Phases 6.1–6.10. Agent phases 6.2, 6.3, 6.6 and 6.7 are
described in [stage-4-5-ai-and-agents.md](stage-4-5-ai-and-agents.md); questions, answers,
conflicts and decisions (6.4–6.5) in [stage-2-3-core-domain.md](stage-2-3-core-domain.md).

## End-to-end flow
1. **Intake** — create a requirement (type picks the template), optionally upload a BRD.
2. **Documents (6.1)** — file checked by content, parsed into statements with page/section;
   a person accepts statements as draft items (with source provenance) or rejects them.
3. **AI analysis (6.2)** — Requirement Analyst produces findings and *draft* questions.
4. **Stakeholders (6.3)** — template suggestions or the Stakeholder Analyst propose people;
   a person confirms.
5. **Discovery (6.4)** — a person reviews drafts, assigns owners and sends questions; owners
   answer; the requirement owner confirms the answer (resolves linked findings). Reminders
   and escalation run on a schedule.
6. **Consolidation (6.5)** — conflicts are recorded and resolved by a recorded decision.
7. **Generation (6.6)** — Requirement Engineer drafts stories, AC, rules, NFRs, constraints,
   edge cases as `ai_suggestion` items.
8. **Validation (6.7)** — people confirm/reject items; Quality Checker scores the version.
9. **Approval (6.8–6.9)** — gate evaluated, submitted, signed off with MFA, baseline 1.0
   locked.
10. **Handoff (6.10)** — architecture/tech lead/QA notified; baseline exported and/or sent to
   Jira.

## documents module (6.1)
- Upload `POST /requirements/{id}/documents` (multipart). Limits: 10 MB (`APP_UPLOAD_MAX_BYTES`;
  the API reads at most limit+1 bytes), PDF ≤ 300 pages, ≤ 400 statements.
- Type decided by **magic bytes**, not the file name or browser header: `%PDF-`, DOCX zip
  with `word/document.xml`; TXT/MD must be UTF-8 without NUL bytes. Refused: other types,
  encrypted PDFs, DOCX containing `vbaProject.bin` (macros).
- Files are parsed (pypdf, python-docx), never executed or rendered. Filename sanitised (no
  path components). SHA-256 stored; the same file cannot be attached twice to a requirement.
- Bytes stored in `documents.blobs` (separate table so listings never load them). Download
  is audited and served with `Content-Disposition: attachment`, `nosniff`, `no-store`.
- Extraction goes through the AI router (task Requirement Analysis, step `document_extraction`), so the same
  classification guard applies to every provider.
- A file the AI could not read is kept with status `failed` and the reason. `POST /documents/{id}/retry`
  (or uploading the same file again) reads it again; a document already read cannot be read twice.
- Accepting statements creates items through `requirements.add_generated_items` with
  `origin=document`, state `draft` (imported human text is not an AI suggestion), and a source
  reference `filename p.N`.

## workflows module (6.8–6.10) — the deterministic orchestrator
- Only people move stages. `POST /transitions` allows the first seven stages (with a reason,
  audited); approval and handoff are reachable only through submit/sign-off/handoff.
- **Approval gate** (`GET /gate`), all must pass before submission:
  mandatory questions answered · no open conflicts · template's mandatory stakeholder roles
  assigned · no `draft`/`ai_suggestion` items · at least one user story · every story has AC ·
  quality score for the **current version** ≥ template minimum.
- **Submit** freezes the version (content hash), cancels earlier pending reviews and creates
  one review per eligible person for each template approval role (assigned stakeholders with
  that role first, otherwise project members with that role). The requirement owner is never
  eligible.
- **Sign-off rules** (`POST /reviews/{id}/decision`): only the named reviewer; approving needs
  `requirement.approve`, **MFA**, still holding the role, not being the owner, and not having
  already signed for another role on the same version (one person, one role). Changes
  requested / rejected need a comment. Each decision records MFA status, auth method and the
  content hash.
- When every approval role has an approval, the baseline is approved (1.0 on first approval)
  and locked; other pending reviews are cancelled. "Changes requested" reopens the draft
  (stage consolidation); "rejected" closes it.
- **Handoff** only for an approved, locked baseline; notifies solution architects, tech
  leads and QA engineers.
- All transitions are stored in `workflows.transitions` and audited.

## integrations module (Jira, 6.10): removed
> Removed on 2026-12-20 (migration 0025). Handoff shows a "Delivery tool" placeholder until another
> tool is chosen. Every mention of Jira in this document describes the earlier build.

- Per-project connection: `simulated` (default, no network) or `live` (Jira Cloud REST v3,
  https only, service account e-mail + **name** of the API-token secret).
- **Sync** (`POST /requirements/{id}/jira-sync`) only for an approved, locked baseline: one
  epic for the requirement, one story per user story (description includes AC and the source
  key). One sync job per requirement version: re-running returns the finished job or retries
  only failed items. `external_links` has unique constraints on the external key, on the
  item, and on the requirement epic, so duplicates are impossible at the database level. Each
  created story is added as a trace link.
- **Import** creates draft requirements from issues (`bug` → bug_fix template, otherwise
  new_feature); already-linked keys are skipped. In simulated mode the issue content is sent
  in the request; in live mode keys can be fetched.

## dashboard module
- `GET /dashboard` (scoped to the caller's projects): counts by stage/status, awaiting
  sign-off, approved, average completeness, AI drafts waiting for review, recent items with
  latest quality score. Owns no tables.
- `GET /me/tasks`: sign-offs assigned to me, questions I own, and for requirements I own:
  changes requested, AI-drafted questions to review, items awaiting confirmation.
- The traceability matrix (7.3) was removed on 2026-12-28: the More menu view, the export section,
  the handoff line and `GET /requirements/{id}/traceability`. Trace links stay stored, because the
  content hash of approved versions covers them.

## Frontend
| Screen | Path | Notes |
|---|---|---|
| Overview dashboard | `/` | stats, the five most urgent tasks, requirements by stage, recent requirements, backend status |
| Projects | `/projects` | one card per project with requirement counts and your role; create (with data classification) |
| Project | `/projects/:id` | requirements list/search/create; Jira connection (PM/PO) |
| Requirement workspace | `/requirements/:id?tab=` | stage stepper + tabs: Overview (move stage), Documents, AI assistants, Stakeholders, Questions, Requirements (items), Quality & approval, Versions |
| My tasks | `/tasks` | two sections, side by side on wide screens: **To do** (own work) and **Waiting for your review** (answers, requirement reviews, sign-offs), each grouped by due date with its own count and type filter; an answer sent for review is a task for whoever confirms it (2026-12-27); the menu shows how many are open |
| Notifications | `/notifications` | opened from the bell in the top bar: all or unread, by day, 25 per page |
| Templates & policies | `/templates?template=<code>` | active templates: roles, sign-offs, AI authority, required sections, standard questions |

- Local sign-in: a user switcher in the top bar lists the synthetic demo users and has an
  "MFA verified" switch; the choice is kept in `sessionStorage` (it is not a credential). It is
  hidden in OIDC mode.
- Buttons are hidden or disabled for usability only; every rule is enforced by the API.
- Tests: `src/test/workflow.test.tsx` (sign-in through the switcher; gate display and
  reviewer approval). All 23 frontend tests pass.

## Change after review: AI suggestion confirmation (2026-12-16)

At the user's request, confirming AI suggestions is now separated from requesting them.

- Backend: `confirm_items` refuses (403 `forbidden`) when any selected item has
  `origin = "ai"` and `created_by` equal to the caller, i.e. the caller started the run.
  The audit trail already records the run id for every confirmation.
- API: `ItemOut` now includes `created_by`, so the UI can explain the rule up front.
- Frontend (Items tab): items are grouped by type, with criteria under their story, and filtered by state. Rejecting
  asks for a reason, which is stored and shown on the item. A locked or rejected requirement offers no changes.
- Frontend (Items tab): items from your own run are marked "From your run: needs someone
  else"; selecting one disables Confirm and shows who must confirm. Reject stays available.
- Tests: `test_requester_cannot_confirm_own_ai_suggestions` (API) and
  `blocks confirming suggestions from an AI run you started` (UI).
- Effect on teams: a project needs a second editor or a subject-matter role to confirm AI
  output. The demo seed already has several.
- No migration: the rule uses existing columns.

## Changes after review: testing fixes and mock alignment (2026-12-16)

**Fixes found by end-to-end testing**
- *Commit before response.* The database session dependency now uses `scope="function"`, so the
  commit (or rollback) happens before the response is sent. Before, a client could be told
  "created" for a write that then failed to commit, or read stale data straight after a write.
  Regression test: `tests/test_db_session.py`.
- *Stakeholders and Questions tabs crashed.* The frontend `Member` type did not match the API's
  flat rows. Type fixed; tests now use the real API shapes (`stakeholders.test.tsx`).
- *Controls follow permissions.* The workspace loads `GET /me/projects/{id}/permissions` and hides
  actions the user cannot take. The API still enforces every rule.

**New requirement page (mock: Stage 1 · Intake).** A full page at `/requirements/new` (not a
dialog), also in the sidebar. Five intake methods are shown; only *Form* is enabled, the others
say "Not enabled yet". Template checklist and hint update as the form is filled; the hint is
deterministic and labelled "Hint" (no model call before submit). Target release is free text.
Attachments: PDF, Word, text, Markdown, 10 MB each. *Submit for AI analysis* creates the
requirement, uploads attachments, starts the Requirement Analyst, waits up to a minute for it to
finish and opens the AI analysis screen.

**AI analysis screen (mock: Stage 2).** `?tab=analysis`, opened from the stepper or after submit.
It shows the analyst summary (labelled *Local rules* when no external model was used, with the
prompt version), findings in four groups (Gaps with risks, Ambiguities, Assumptions, Scope
questions) with *Dismiss* (`requirement.edit`) and *Ask stakeholder* (`stakeholder.manage`), the
detected profile (type, impact, systems, most similar earlier requirement in the same project) and
the number of draft questions, with *Next: assign stakeholders*. It polls while the run is queued
or running.
- API: `GET /requirements/{id}/analysis` (read-only) and `POST /requirements/{id}/findings/{fid}/ask`
  (drafts one question linked to the finding; asking again returns the same draft; the question
  stays a draft until a person assigns an owner and sends it).
- Analyst output gained `summary` as narrative text, `profile` (impact, reason, systems) and a
  `title` per finding; prompt version `analyst-v2`. Migration `0016` adds `findings.title`.
- Workflow: after a successful analyst run, the workflows module moves a requirement from *Intake*
  to *AI analysis* (a recorded transition). That is the only automatic move; it approves nothing.
- The stepper uses the mocks' stage names and each stage opens its working view. Stage changes
  remain workflow actions.

## Database migrations
| Revision | Schema | Change |
|---|---|---|
| `0013_documents` | `documents` | documents (unique requirement+sha256), blobs, statements |
| `0014_workflows` | `workflows` | transitions, reviews, handoffs |
| `0015_integrations` | `integrations` | jira_connections, external_links (3 unique rules), sync_jobs (unique requirement+version), sync_job_items |
| `0016_finding_title` | `requirements` | findings.title (nullable short headline for the AI analysis screen) |
| `0017_simplify_stakeholder_roles` | `policies` | templates v+1 with business-requirement-phase roles only (stage 8) |
| `0018_review_rounds` | `workflows` | reviews.kind (review / signoff) and reviews.checklist (stage 8) |

## Tests
`test_documents.py` (3: text extraction with provenance, duplicate refusal, prompt-injection
text does not approve; DOCX; unsafe files refused), `test_workflows.py` (5: gate needs quality;
full approval with MFA and maker-checker; request changes reopens; manual transitions;
inbox and dashboard), `test_integrations.py` (3: live config needs https + secret name;
sync only approved and idempotent; import skips duplicates).

## Browser check (local)
Signed in as the demo BA, opened the demo project, created a requirement through the dialog,
ran the Requirement Engineer (11 AI suggestions stored, run succeeded via the local
heuristic) and opened the approval gate (correctly blocked: missing stakeholder roles,
unconfirmed items, no quality report). Three defects were found and fixed (CORS for dev
headers, background run visibility, workspace remounting while polling). The complete
submit → MFA sign-off → baseline → Jira path is covered by API tests, not clicked through in the
browser.

## Known limitations
- File bytes in PostgreSQL; move to encrypted in-region object storage for volume.
- No antivirus scan on upload yet (add ClamAV or the organisation's scanning service).
- Scanned PDFs (images) produce no text; OCR is not included.
- Reminders/dispatch run via admin endpoints; schedule them (cron/worker) in production.
- Background tasks run in the API process; a worker queue is needed for scale.
- Jira live mode not tested against a real Jira instance.

## Risk & Controls Note
- **Regulatory/data protection:** uploaded BRDs can contain personal or customer data; users
  are warned to use synthetic data; documents are project-scoped and downloads audited. A
  retention period for documents needs a DPO decision.
- **Security:** content-based type checks, macro/encrypted refusal, no execution, size
  limits, safe download headers; approval needs MFA, maker-checker and one role per person;
  locked baselines with content hash; Jira token never stored in the database.
- **Data residency:** Jira Cloud stores data in Atlassian regions — confirm the tenant's data
  residency (or use Jira Data Center in-region) before enabling live sync; e-mail contains no
  requirement content.
- **Required approvals:** DPO (document retention, Jira residency), CISO (upload scanning,
  Jira service account scope), business owner per template (approval roles).
- **Residual risk:** Medium (no malware scanning yet; live Jira untested).
