# Domain Model (conceptual)

Core concepts and rules of the Requirement Phase. **This is not a database schema** — tables are
designed in the phases that build them (from 2.3). This document keeps those phases consistent.

## 1. Core concepts

| Concept | Description | Owning module |
|---|---|---|
| Project | A delivery context (e.g. *Corporate Banking Portal*) with members and releases | `projects` |
| Requirement | A business need tracked from intake to baseline (key e.g. REQ-014) | `requirements` |
| Requirement item | A unit inside a requirement: business rule, user story, acceptance criterion, NFR, constraint, edge case, assumption | `requirements` |
| Source reference | Where an item came from: document + section + page, question, decision, Jira issue, or manual entry | `requirements` (refs to `documents`, `stakeholders`, `integrations`) |
| Version / baseline | Snapshot of a requirement and its items; an approved version is a locked baseline | `requirements` |
| Template | Versioned policy for a requirement type | `policies` |
| Stakeholder assignment | A person in a role with a responsibility (input / review / approve) and due date | `stakeholders` |
| Question | Clarification question with owner, due date, mandatory flag, rationale, affected items | `stakeholders` |
| Answer | Attributed response to a question, with optional evidence | `stakeholders` |
| Conflict | Two or more answers that disagree | `stakeholders` |
| Decision | Resolution of a conflict or open point, with decider and rationale | `stakeholders` |
| Review | Role-based review outcome (approved / changes requested / missing requirement) | `workflows` |
| Sign-off | Named, MFA-authenticated approval of a version | `workflows` |
| Trace link | Link between items and artefacts (REQ → US → AC → TEST → external issue) | `requirements` (external IDs via `integrations`) |
| Agent run | One execution of an agent: inputs, outputs, model, tokens, cost, duration, status | `agents` / `ai_providers` |
| Audit event | Immutable record of an action | `audit` |

## 2. Rules

### R1 — Stage and status are separate
- **Stage** = where the requirement is in the workflow:
  `intake → ai_analysis → stakeholders → discovery → consolidation → generation → validation → approval → handoff`
- **Status** = its condition: `draft`, `in_clarification`, `in_review`, `changes_requested`,
  `approved`, `rejected`.
- A reviewer can send a requirement back to `discovery` **for one topic** without discarding
  other reviews.

### R2 — Every item has provenance and a confirmation state
- Confirmation state: `ai_suggestion → stakeholder_confirmed → approved`
  (plus `rejected`, `unresolved`).
- Every item stores at least one **source reference** and the **actor** who confirmed it.
- An assumption is never silently promoted; it must be confirmed by a person.

### R3 — Only humans approve
- AI may create suggestions, drafts, scores and proposals. It never confirms or approves.
- Sign-off requires a named, authenticated user with MFA, in a role the template allows.
- What AI may do on its own is configured per template (**AI authority**), and every use of that
  authority is audited.

### R4 — Baselines are immutable
- Approving creates a locked baseline version (e.g. v1.0).
- Any later change creates a new version, goes through change control and reopens approval for
  the affected items.
- Versions can be compared.

### R5 — Approval gate
A version can be signed off only when the template's gate conditions pass, for example: mandatory
questions answered, required reviews approved, no unconfirmed AI drafts, quality score ≥ template
minimum, every story has acceptance criteria, trace links complete.

### R6 — One requirement, no duplicates
An external issue (e.g. a Jira story) can be linked to at most one requirement item. Sync is
idempotent and partial failures are retryable.

### R7 — Attribution and audit everywhere
All state changes record who, what, when and before/after values in the audit log.

### R8 — Synthetic data only
Development, tests and demos use synthetic data. No real customer, account or production data.

## 3. Identifier conventions

| Entity | Human key example | Internal ID |
|---|---|---|
| Requirement | REQ-014 | UUID |
| User story | US-002 | UUID |
| Acceptance criterion | AC-003 | UUID |
| Business rule | BR-01 | UUID |
| NFR | NFR-001 | UUID |
| Question | Q-03 | UUID |
| Conflict | C-02 | UUID |

Human keys are unique within a project and never reused.
