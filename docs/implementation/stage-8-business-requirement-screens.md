# Stage 8 — Business requirement phase, screen by screen (mocks 03–25)

Date: 2026-12-16. Status: built and checked, awaiting review. Synthetic data only.

## Goal

Replace the workspace's nine nested tabs with one screen per stage, as the mocks show. The stage
stepper is the navigation. External tools (Jira, email/Teams, calendar workshops) keep their place
in the UI but are not implemented yet; every stage can be completed without them.

## Screens

| Stage (stepper) | Mock | Screen | Primary action |
|---|---|---|---|
| 1 Intake | 03, 04 | Requirement summary, source documents and extracted statements | Run AI analysis |
| 2 AI analysis | 06 | Summary, 4 finding groups, detected profile, draft questions | Next: assign stakeholders |
| 3 Stakeholders | 07 | Policy banner, include / role / person / responsibility / why / questions / respond by | Send questions |
| 4 Req. Discovery | 08, 10 | Clarification board: Open · Answered needs BA check · Confirmed; question page | Consolidate answers |
| 5 Consolidate | 12, 13 | Consolidated statements, conflicts and decisions, overdue responses | Generate spec |
| 6 Generate | 14–17 | Tabs: User stories · NFRs & constraints · Rules & edge cases · Quality | Send for review |
| 7 Validate | 18, 19 | Role-based review with checklist; request changes; report missing requirement | (reviewers decide) |
| 8 Approve | 20 | Approval gate and sign-off status | Request sign-off |
| 9 Handoff | 21, 25 | Locked baseline contents, package checklist, next step | Hand off package |

Supporting views that are not stages (documents, versions, export) move into a
"More" menu on the requirement header.

## Stakeholder roles — kept to what the business requirement phase needs

Six roles, down from fourteen offered before:

| Role | Responsibility | When |
|---|---|---|
| Product Owner | Approve | Always (owns scope and priority) |
| Business Analyst | Input | Always (writes and coordinates the requirement) |
| Compliance officer | Approve | Payment, regulatory and API templates |
| Security | Approve | Payment, regulatory and API templates |
| Solution Architect | Input | When systems or integrations are involved |
| QA Engineer | Review | Optional; checks acceptance criteria are testable |

Operations, data owner, UX, tech lead, developer and DevOps are no longer suggested here; they can
be involved in later phases. The RBAC roles themselves are unchanged. Templates move to a new
version with the shorter lists (migration 0017); requirements already created keep the template
version they were created with.

## Review and sign-off (mocks 18–20)

Two rounds, as in the mocks:

1. **Validate (review).** "Send for review" freezes a draft version and asks each assigned
   stakeholder with responsibility Approve or Review (except the owner) to review it. A reviewer
   can approve, request changes, or report a missing requirement. Reporting a missing requirement
   drafts a clarification question for the chosen person and returns the requirement to
   discovery; reviews already given stay.
2. **Approve (sign-off).** The gate now also requires all reviews to be approved. "Request
   sign-off" asks the template's approval roles to sign, with MFA, as before. When every role has
   signed, the baseline is locked.

No AI step approves, confirms or signs anything.

## Question due dates and Elicitation filters (added 2026-12-21)

- **Due date: the requirement owner's call.** On a question page, the requirement owner sees a **Due date** field with Set and Clear, until the question is confirmed or closed.
  - The API refuses a due date change from anyone else (403) and refuses past dates.
  - The assignee of an open question gets a notification ("due date is now …").
  - The audit records the old and new dates.
  - A reviewer can still set a "respond by" date when raising a question at Validate.
- **Elicitation filters:** a bar above the board narrows the three columns by text (key or question), assignee (including Unassigned), **Assigned to me**, section, mandatory or optional, and due date (overdue, due in 7 days, no due date). The board opens on the signed-in person's own questions, or on everyone's when they have none in this requirement; a choice is kept while they open questions and come back. It shows "Showing N of M" with Clear. The progress line still counts every question.
- Filtering runs in the browser, because the board already holds every question of the requirement. No new endpoint is needed.

## Deleting a project (added 2026-12-21)

- **Who:** a project manager or product owner of the project (`project.manage`). The project page shows **Delete project**. The person types the project key and a reason of at least 10 characters.
- **What happens (soft delete):** the status becomes `deleted`, and the time, the person and the reason are stored. Every project permission is then refused for everyone, administrators included, through one check in identity (`set_project_gate`). The project disappears from lists, and direct links to it, its requirements, questions, documents and AI runs stop working. Nothing is erased.
- **Restore:** only administrators see **Deleted projects** on the Projects page, with who deleted each one, when and why. **Restore** brings a project back exactly as it was.
- **Audit:** `project.deleted` (with the reason) and `project.restored`.
- **Key:** a deleted project's key stays reserved, so old references can't point at a new project.
- **Not built:** permanent erasure. It should follow the retention schedule as a separate, approved purge job, not a button.
- Endpoints: `POST /projects/{id}/delete`, `GET /projects/deleted` (administrators), `POST /projects/{id}/restore` (administrators). Tests: `tests/test_project_delete.py`.

## Changing who is involved in a template (added 2026-12-22)

- **Who:** template managers (`template.manage`, administrators). **Templates & policies → Who is involved → Change** opens a dialog with each role and two boxes: **Takes part** and **Signs off**.
- **Rules:** at least one role must sign off; only known roles are accepted. Removing the compliance officer's or security's sign-off shows a warning to agree it with compliance and record that in the reason.
- **Versioned, never edited in place:** saving publishes the next version (`POST /templates/{id}/versions`) and retires the old one. Requirements already started keep the version they began with; new ones use the new version.
- **Reason required:** a new version must carry `change_note` (10 to 500 characters). The audit event `template.version_published` stores it, the previous version number, and the before and after of who takes part, who signs off, the quality bar and AI authority.
- Tests: `tests/test_policies.py`, `src/test/templates.test.tsx`.

## Deleting a requirement (added 2026-12-22)

- **Who:** a project manager or product owner of the project (`project.manage`). The requirement's **More** menu shows **Delete requirement**; the person types the requirement key and a reason of at least 10 characters.
- **When it is refused (409):** an approved or locked baseline (change it through a change request instead) and a requirement awaiting review or sign-off (request changes first). The menu item is disabled with the reason.
- **What happens (soft delete):** the time, the person and the reason are stored on the requirement. It disappears from the project list and its counts, the dashboard and task lists, and the Requirement Analyst's existing-system checks (with its documents); direct links return 404 and nothing can be done to it. Versions, items, answers and the audit trail are kept.
- **Restore:** project managers see **Show deleted requirements (N)** under the project's requirement list, with who deleted each one, when and why. **Restore** brings it back exactly as it was. Its key is never reused.
- **Audit:** `requirement.deleted` (with the reason, status and stage) and `requirement.restored`.
- **Migration `0029`:** `requirements.deleted_at`, `deleted_by`, `delete_reason`.
- Endpoints: `POST /requirements/{id}/delete`, `GET /projects/{id}/requirements/deleted`, `POST /requirements/{id}/restore`. Tests: `tests/test_requirement_delete.py`, `src/test/requirementDelete.test.tsx`.

## External tools: UI kept, not implemented

| Where | What the user sees | How to proceed without it |
|---|---|---|
| New requirement: Import from a tool | Card shown, "Not enabled yet" | Use the form |
| Handoff: Delivery tool | Panel "Delivery tool", not connected | Handoff does not need it |
| Handoff: delivery tool line in package | Line marked "Not connected" | Not required for completeness |
| Discovery: Schedule workshop | Button disabled, "Coming later" | Answer questions in the app |
| Reminders "by email and Teams" | Sent as in-app notifications | In-app notifications and My tasks |

## What was built

### Backend

| Change | Where |
|---|---|
| Migration **0017**: every active template gets a new version with the shorter role lists; old versions are deactivated, not edited | `alembic/versions/0017_simplify_stakeholder_roles.py` |
| `PHASE_ROLES`, `responsibility()`; only phase roles can be assigned (422 otherwise); AI suggestions outside them are dropped | `stakeholders/service.py`, `stakeholders/contracts.py` |
| Stakeholder overview adds responsibility, question count and respond-by per person, and the template policy | `GET /requirements/{id}/stakeholders` |
| "Send questions": keep mandatory + ticked people, give each draft an owner (suggested role → BA → owner), send | `POST /requirements/{id}/stakeholders/send-questions` |
| In-app reminders and escalation (email/Teams later) | `POST /requirements/{id}/questions/remind` |
| Migration **0018**: `reviews.kind` (`review` / `signoff`) and `reviews.checklist` | `alembic/versions/0018_review_rounds.py` |
| Review round: send for review (Generate → Validate), approve / request changes (→ Generate), report missing requirement (one mandatory question, → Discovery) | `POST …/send-for-review`, `POST …/reviews/{id}/decision`, `POST …/reviews/{id}/missing` |
| Gate check "All required reviews approved"; fails if content changed after review (content hash) | `workflows/service.py` `_reviews_check`, `requirements.content_hash` |
| Sign-off counting ignores review-round rows; edits are blocked during review as well as sign-off | `workflows/service.py`, `requirements/service.py` |
| My tasks show "Review …" separately from "Sign off …" | `dashboard/api.py` |
| My tasks show "Review <name>'s answer to Q-…" to the person who confirms it, until it is confirmed or reopened. The elicitation board marks those cards "Waiting for your review" and includes them in its starting filter (added 2026-12-27) | `dashboard/api.py`, `DiscoveryScreen.tsx` |

### Frontend

One screen per stage under `features/requirements/stages/` (`IntakeScreen`, `StakeholdersScreen`, `DiscoveryScreen` + `QuestionPage`, `ConsolidateScreen`, `GenerateScreen`, `ValidateScreen`, `ApproveScreen`, `HandoffScreen`; AI analysis kept as `AnalysisScreen`). The nested workspace tabs are gone. With no `?tab=` the page opens the current stage; old links (`overview`, `questions`, `approval`) still work. Breadcrumb "Requirements / REQ-xxx / Stage". Documents, all items, AI runs and versions are in **More**. Each screen's main action records the forward stage move with a reason (audited); none can reach approval or handoff.

## Elicitation must be complete before Consolidate (added 2026-12-16)

- Consolidate and every later stage stay locked until **every question is confirmed** (or closed with a reason). Unsent drafts count as not confirmed.
- API: a forward move past Discovery (`POST …/transitions`) and `send-for-review` return 409 "N questions are not confirmed yet" (`stakeholders.unconfirmed_questions`, `workflows._require_elicitation_done`). This also applies when a reviewer sends a requirement back with a new question.
- UI: stepper steps after Elicitation are disabled (tooltip shows how many are left), a link to a locked stage opens Elicitation with a note, and "Consolidate answers" is disabled until the count is zero. The step for the stage the requirement is already at always opens.
- Old template versions: requirements created before migration 0017 stay on their old template version. Role lists are now filtered to the six phase roles when a template is read (`policies.PHASE_ROLES`, `_spec`), so those requirements are not asked for, or blocked by, roles that can no longer be assigned (found when REQ-011 was given an operations stakeholder).

## Project members (added 2026-12-16)

- The project page has a **Members** section: everyone sees who is in the project and their roles. Anyone with `project.manage` (project manager, product owner, administrator) can add people from the directory, change their roles, or remove them. The roles offered are project manager plus the six phase roles; roles from later phases that a person already holds are kept when their roles are edited. An info note lists the phase roles nobody holds yet.
- **Several at once (2026-12-27):** "+ Add members" lists the directory with tick boxes and a search over name, email and job title. Each ticked person gets their own roles; the role their job title suggests is chosen to start with and can be changed. `POST /projects/{id}/members` (at most 50 people) adds all of them or none, and refuses someone who is already a member instead of replacing their roles. Removing someone now asks first.
- Uses the existing endpoints `PUT/DELETE /projects/{id}/members` and `GET /users/directory` (name, email, job title only). Every change is audited (`project.member_added`, `project.member_updated`, `project.member_removed`).
- New guard: the last project manager or product owner can no longer lose that role through an edit (409); removing them was already blocked.
- The **Add stakeholder** dialog now asks for the role first and lists the people who hold it, then everyone else. If nobody holds the role, it links to the project's members.
- Stakeholders with roles outside the phase (added before the roles were narrowed) are hidden on the stakeholder screen and dropped when questions are sent.
- The dev user switcher lists only people holding a phase role in a project, plus project managers (on the platform or in a project) and administrators. "New requirement" was removed from the sidebar; it is started from a project page.

## AI providers admin screen (added 2026-12-17)

> Reworked on 2026-12-26: models are chosen for five tasks, each with an optional fallback; Gemini, Claude and OpenAI are provider types; connections can be tested; the offline rules engine is gone. See [stages 4–5](stage-4-5-ai-and-agents.md). The list below describes the first version.

- New page **AI providers** (`/admin/ai`), shown in the sidebar only to people with `ai.configure` (administrators). It uses the existing admin API from stage 4–5; no backend change.
- Sections:
  - **Status banner:** whether any task sends content to an external model. Today none do: every task uses the local rules engine, so no data leaves.
  - **Which model does each task:** one row per AI task. Only models whose provider and model are both switched on can be chosen.
  - **Providers:** Anthropic, an in-region chat-completions gateway, or the local engine; where data is processed, the highest data level it may receive, whether its key is configured, and an on/off switch.
  - **Models**, and **usage this month** with a monthly token limit.
- Controls on the screen (the API enforces them all):
  - There is no field for an API key. Only the secret *name* is entered; the server reads `APP_SECRET_<NAME>` from the environment or secrets manager.
  - New providers are added switched off.
  - An external provider approved above Internal needs an approval reference (DPIA or data-residency approval).
  - The provider's own retry on another of its models is off by default.
  - Every change is audited (`ai_provider.*`, `ai_model.*`, `ai_route.set`, `ai_budget.set`).
- Not built: a "test connection" button (it would send a request to the provider; to be added with the first real provider).
- Test setup: the async wait for UI tests was raised from 1 s to 3 s, because the full parallel run had become timing-sensitive.

## Deleting AI providers and models (added 2026-12-18)

- `DELETE /api/v1/admin/ai/providers/{id}` and `DELETE /api/v1/admin/ai/models/{id}` return 204. They need `ai.configure` and MFA, like every AI admin change.
- **Refused (409)** while a task is routed to the model, or to any model of the provider ("Route those tasks elsewhere first").
- Deleting a provider deletes its models. Pending four-eyes requests for the provider or its models are cancelled with a reason.
- Each deletion is audited (`ai_provider.deleted` or `ai_model.deleted`) with a snapshot: name, kind, address, secret reference name and model IDs. The secret value is never stored or logged.
- Usage records keep the provider kind and model name as text, so cost and usage history survive a deletion.
- No second approver is needed: deleting removes an AI path and doesn't open one.
- UI: a **Delete** button on each provider and model row, with a confirmation dialog. Rows that are in use show a disabled button with the reason.
- Tests: `tests/test_ai_admin.py` (routed refusal, cascade and cancellation, local engine, MFA) and `src/test/aiProviders.test.tsx`.

## Workspace redesign: top bar, header, lifecycle, Intake (added 2026-12-17)

Matches the supplied Intake design. The sidebar is unchanged.

- **Accent colour:** indigo `#5B5BD6` (`brand.indigo` in `app/theme.ts`). The sidebar keeps its teal.
- **Top bar** (`app/layout/TopBar.tsx`, `TopBarTools.tsx`):
  - Breadcrumb trail on the left. Pages set their own trail with `usePageCrumbs` (`app/layout/crumbs.ts`), for example 📁 › REQ-012 › Intake.
  - On the right: **Search**, then the **notifications bell**, then the dev sign-in badge and user switcher, which are unchanged.
  - Search looks up requirements by key or title, only in projects the person can open.
  - The bell shows the latest 20 notifications, marks them read, and opens their links. A notification about a question (sent to you, ready for review, reopened, reminder, escalation, new due date, or a mention in its discussion) opens that question's page, freshly loaded (2026-12-27).
- **Requirement header** (`WorkspaceHeader.tsx`):
  - Key, status pill, baseline-locked chip, title, and a "type · priority · owner" line.
  - **View audit trail** opens Versions & changes.
  - **Export** opens the export dialog (see [exports.md](exports.md)).
  - **⋯** opens the extra views.
- **Requirement lifecycle:** a card with nine segmented stage bars (done ✓, current in indigo, locked 🔒) and an "N of 9 stages complete" summary. Stage locks are unchanged.
- **Stage header:** "Stage N of 9", the stage name with a Complete / In progress / Locked chip, its purpose, and a **Next stage** button that is disabled while that stage is locked.
- **Intake body:**
  - Submitted requirement card with Copy text and a "Synthetic data only" notice.
  - Source documents card: file count; a locked-baseline notice with an Open change request link; a drag-and-drop upload area that only editors see.
  - A dark "Ready for AI analysis" panel.
  - Side cards for Details, Data handling and Roles. Data handling shows the project classification and its AI rule. Roles shows the owner, the approver from the approved sign-off, and the advisory AI assistant.
- **Not shown on purpose:** "Data in scope", "Systems touched" and "Hosting region" from the design are not recorded on requirements yet. Hosting region reads "Not recorded on the platform yet". Showing real values needs new fields and an Alembic migration.

## Stage locks and screen design (added 2026-12-17)

- **Stages open in order.** You can open the current stage and every earlier one. Later stages stay locked until the current stage's required step moves the requirement forward. The tooltip and redirect message say "{Stage} opens once {current stage} is complete". Two stages open early because their step happens on them: **AI analysis** right after intake (the analysis is run there), and **Handoff** once the approved baseline is locked. The elicitation rule still applies on top of this: nothing after Elicitation opens while a question is unconfirmed. Rule: `lockedByProgress` in `features/requirements/shared.ts`, with tests in `src/test/stageLocks.test.ts`.
- **One look for every stage screen:**
  - Theme (`app/theme.ts`): lighter borders, 12 px cards with a soft shadow, uppercase table headers on a light background with row hover, smaller chips, alerts with a matching border, flat buttons. Plain links inside screens use the brand colour and underline on hover.
  - Each screen opens with "Stage N of 9 · current/done", the stage name and one line on what happens there (`STAGE_PURPOSE`).
  - The stage bar sits in a bordered strip without scrollbars on desktop. Breadcrumbs are grey links with a › separator. The version, owner and More menu stay on one line.
  - Lighter grey panels on Analysis, Consolidate and Elicitation.
- UI tests: the default per-test limit was raised from 5 s to 15 s (`vite.config.ts`). The full parallel run had become timing-sensitive, and every test passes on its own.

## Free-text intake (added 2026-12-17)

- **Free text** is now the first intake method and is selected by default; **Form** is the second. Import from a tool and Meeting notes stay disabled ("Later phase"). `?method=form` opens the form directly.
- **Documents are attached here** (added 2026-12-20), in both Free text and Form; the separate "Upload document" card was removed. With a file attached the main button is **Next: review document**. It opens `?tab=review`: every statement found is ticked, and **Accept and run AI analysis** accepts the ticked ones and starts the analysis. Unticked statements stay pending in Source documents and are not analysed. A failed reading shows its reason and **Try again**. Source documents (More menu) is for adding files later and for looking back. Intake leads to the same review, and AI analysis warns, while statements are still waiting before the first run.
- Screen (mock 03): a dummy-data warning, an optional title (left empty, the first sentence becomes the title, shortened to 80 characters), priority, a free-text description with a character count, and "Add more detail" chips (Who uses it, Approval rules, Limits, Why it matters, If something fails). Each chip adds a prompt line to the text.
- **Description check:** shows who / what / why / rules as "Found" or "AI will ask", updated as you type.
- **Requirement type is suggested, not asked for:** "Looks like: New feature" with a **Change** link. The type is still needed, because it picks the template (mandatory sections, question bank, sign-off roles). The AI analysis then confirms it.
- Both checks are fixed keyword rules in the browser (`features/requirements/freeTextRules.ts`). Nothing typed is sent to an AI provider until the person presses **Analyse with AI**, which creates the requirement (`intake_channel: free_text`) and starts the analysis, exactly as the form's submit does.
- No backend or migration change: the API already accepted `free_text` and chose the template from the type.

## AI provider hardening (added 2026-12-17)

Why: an administrator account that could edit a provider's address could otherwise point a stored key at another server, and one person alone could start sending requirement content outside the platform.

| Control | Where it is enforced |
|---|---|
| **A key is only sent to hosts the deployment allows.** `APP_SECRET_HOSTS_<REF>` (comma-separated host names) is set next to `APP_SECRET_<REF>` by whoever runs the deployment, never through the app. The key is released only for an `https` address on port 443 with no user name or password, whose host is on that list. | `app/shared/secrets.py` (`resolve_for`), used by AI calls and Jira |
| **AI keys have their own names.** AI providers must use `AI_<NAME>`. So one integration cannot pick up another's key. | `ai_providers/schemas.py` |
| **Anthropic providers have no editable address.** Calls always go to `https://api.anthropic.com`, and a `base_url` is refused. Gateway calls never follow redirects. | `ai_providers/adapters.py`, `admin.py` |
| **MFA for every change.** Changing or approving AI settings needs `ai.configure` and an MFA sign-in. Reading them does not need MFA. | `ai_providers/admin.py` |
| **Four-eyes approval.** Switching on an external provider, routing a task to an external model and allowing a model fallback become *change requests* (HTTP 202). They take effect only when a different administrator, with MFA, approves. Rejecting needs a reason. Only the requester can cancel. Other administrators get an in-app notification. | `admin.py`, `api.py` (`/admin/ai/changes`, `/approve`, `/reject`, `/cancel`) |
| **Approval is re-checked.** At approval the provider settings must match what was requested, the key must be set and its host allowed, and the data-level rule must still hold. Otherwise the approval is refused or the request is cancelled. | `admin.approve` |
| **Editing switches it off.** Changing an external provider's address, secret name or (upward) data level switches it off and cancels its pending requests. Switching it on again needs a new approval. | `admin.update_provider` |
| **The safe direction is immediate.** Switching off, or moving a task back to the local engine, needs no approval. | `admin.py` |
| **Local `.env` only in local development.** `APP_SECRET_*` lines in `services/platform-api/.env` (git-ignored) are read only when `APP_ENV=local`. Real environment variables win. Tests never read `.env`. | `secrets._local_dotenv`, `tests/conftest.py` |

- Migration **0019** `ai_providers.change_requests`: action, target, settings snapshot, summary, status, decision. Every step is audited (`ai_change.requested/approved/rejected/cancelled`).
- Screen: a **Changes waiting for a second administrator** section with Approve / Reject (your own requests show "Waiting for another administrator" and Cancel). A "Key may be sent to" column shows the target host and the hosts the server allows. There is an MFA notice when signed in without MFA, a "Sent for approval" message after a 202, and the secret name must start with `AI_`.
- Seed: a second synthetic administrator `admin2@example.test` (Noor Admin), so approvals can be tried locally.

### Connecting a provider (example: a gateway with an OpenAI-compatible API)

1. Put the key in the secrets manager, or for local development only in `services/platform-api/.env`. Use synthetic or non-sensitive data while testing:
   `APP_SECRET_AI_MYGATEWAY=<key>` and `APP_SECRET_HOSTS_AI_MYGATEWAY=<gateway host>`. Restart the API.
2. Admin 1 (with MFA): **+ Add provider**, type *In-region gateway*, Gateway URL, secret name `AI_MYGATEWAY`, data level Internal. Then add a model.
3. Admin 1 switches the provider on, which creates a request. Admin 2 approves it. Route a task the same way (another approval).

## Not implemented (placeholders only)

- A delivery tool (Jira was removed on 2026-12-20; the panel and package line say "Not connected").
- Schedule workshop / Escalate to workshop (disabled, "Coming in a later phase").
- Email and Teams delivery of questions and reminders (in-app notifications only).
- Attach evidence on an answer.
- AI-proposed conflict resolution (mock 12): the BA chooses a position and records a rationale; no agent proposes one yet.

## Known limitation

AI help needs a model approved for the project's data level. Without one, the AI steps show an error and the work is done by hand.

## Checks (2026-12-17, after AI provider hardening)

- Backend: pytest 157 passed; ruff check and format clean; mypy clean (116 files). Migration 0019 applied to the dev database; the second admin was seeded.
- Frontend: tsc, eslint clean; vitest 51 passed (11 files), on two runs in a row; production build OK. After free-text intake: 52 passed. The slow new-requirement test's limit was raised from 15 s to 30 s (it was timing out only under the parallel run).
- Browser: `/admin/ai` loads against the restarted API with the approvals section, host column and routing note.

## Checks (2026-12-16)

- Backend: pytest 140 passed (after project members); ruff check and format clean; mypy clean (116 files). Migrations 0017 and 0018 applied to the dev database.
- Frontend: tsc, eslint clean; vitest 49 passed (11 files); production build OK.
- Browser walkthrough with synthetic data (REQ-012): intake → AI analysis → stakeholders (4 roles, 7 questions) → discovery (answer confirmed on the question page) → consolidate (conflict decided, D-01) → generate (maker-checker hint, edge case Applies / Not needed) → validate (checklist approval, report missing requirement → Q-08 → back to discovery; gate then required a new review because content changed) → approve (blocked without MFA, then signed) → baseline v1.0 → handoff without Jira.
- Bug found in the walkthrough and fixed: reporting a missing requirement recorded the reviewer's own review as "cancelled" instead of "changes requested". Regression assertion added. The REQ-012 dev record keeps the old value.

## Risk & Controls Note

- **Regulatory / data protection:** no new personal data fields. Reviewer checklists and send-back reasons are stored with the review and audited (`review.approved`, `review.missing_requirement`, `question.reminded`, `question.escalated`). Walkthrough used synthetic data only.
- **Security:** approvals stay human-only. The review round needs `review.submit` and the assigned reviewer; sign-off still needs `requirement.approve`, the template role, MFA and maker-checker (owner cannot approve; one person signs for one role). Content is frozen during review and sign-off, and a review stops counting if the content hash changes. No AI step confirms, approves or signs.
- **Data residency / cross-border:** no new external calls. Jira, calendar, email and Teams are deliberately not connected; when they are, each needs a residency and DPA review (KSA/UAE/Bahrain) before enabling.
- **Required controls / approvals:** review migrations 0017–0019 before any shared environment; set `APP_SECRET_HOSTS_<REF>` with every AI key and keep at least two administrators with MFA; confirm the six phase roles and per-template approval roles with Compliance; approve each external integration separately later.
- **Residual risk:** Low for this change. Medium for the quality signal, which depends on the chosen model: the gate stays strict, so the risk is friction, not a weaker control.

## Nobody can review: said early (added 2026-12-27)

The owner never reviews or signs off their own requirement, so a requirement whose owner is the only
approver used to fail only at "Send for review". Now:

- **Project members** and the **Add members** dialog say when a role that every template needs for
  sign-off (product owner) is held by nobody, or by one person only.
- From **Stakeholders** to **Approve**, a warning says who is missing and offers the fix: add another
  approver as a stakeholder, change the owner, or open the project members (`reviewerCheck.ts`).
- **Generate**: "Send for review" is off while nobody could review.
- **Change owner** is in the requirement's More menu. It needs `requirement.edit`, is audited, and
  notifies the new owner.
- Sign-off is requested only from people who hold the role in the project. If the owner is the only
  one assigned, the project's other holders are asked.

## Who works on requested changes (added 2026-12-29)

- Each line of a "Request changes" comment is a checklist item assigned to the **requirement's owner**:
  they are notified, get a task in My tasks that opens the checklist, and are the only one who can
  mark it done or open it again (403 for anyone else, project managers and product owners included).
  If the owner is away, change the owner first.
- **Request changes** means the text needs correcting: back to Generate, with the checklist.
  **Report missing requirement** means something was never decided: one question goes to a chosen
  person and the requirement returns to Elicitation. The review screen says this under the buttons.

Risk & Controls: this tightens separation of duties, because a reviewer can no longer close their own
finding. No new data is stored. Residual risk: Low.
