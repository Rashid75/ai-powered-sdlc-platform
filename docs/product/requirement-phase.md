# Module 1 — Requirement Phase

**From a vague idea to an approved, traceable baseline.**

## Why

*"We need to allow corporate banking users to create and manage beneficiaries."* is one
sentence, not a requirement. It leaves open who can create and approve, whether maker-checker
applies, which fields are mandatory, limits, editing after approval, rejection handling,
notifications, and security and audit rules. Every unanswered question becomes rework in
development, QA or UAT.

## Expected outcome: five outputs, one approved baseline

| # | Output | Content |
|---|---|---|
| 1 | Business requirements | Goals, scope, business rules |
| 2 | Stakeholder inputs | Decisions, feedback and approvals — attributed |
| 3 | User stories + acceptance criteria | Testable functional requirements (Given / When / Then) |
| 4 | NFRs + constraints | Security, performance, availability, usability, compliance; regulatory, technical, data, business constraints |
| 5 | Approved baseline | Validated, versioned, ready for architecture and development |

The goal is not "AI turns a paragraph into user stories". It is a structured process that gets
input from the right people, finds gaps, resolves conflicts and produces requirements that
developers and QA can use.

## Workflow: nine stages

| # | Stage | Owner | What happens |
|---|---|---|---|
| 1 | Intake | PO / BA | Submit via form, free text, document upload, import from a tool or meeting notes; record created |
| 2 | AI analysis | AI | Gaps, ambiguities, assumptions, scope questions; draft clarification questions |
| 3 | Stakeholder identification | AI suggests, BA confirms | Who gives input, who approves, by when |
| 4 | Elicitation / discovery | Humans | Answers, workshops, documents |
| 5 | Consolidation | AI + BA | Merge answers, flag conflicts and open items; record decisions |
| 6 | Generation | AI | Stories, acceptance criteria, rules, edge cases, NFRs |
| 7 | Validation | Humans (BA, QA, Architect, Security) | Role-based review; send back if something is missing |
| 8 | Approval | Humans (authorised approvers) | Approval gate; signed, versioned baseline |
| 9 | Handoff | BA / PO | Traceable package to architecture / UI-UX / development |

Stages 2, 5 and 6 are AI-heavy. Stages 4, 7 and 8 are human-owned.

**Not strictly sequential:** QA and Security review in parallel. A missing requirement found in
review sends the item back to clarification **for that topic only**; existing reviews stay but
reviewers re-check if their items change.

## Agents: four focused agents, one deterministic orchestrator

| Agent | Responsibility |
|---|---|
| Requirement Analyst | Reads the submission and sources; finds gaps, ambiguities and assumptions |
| Answer Checker | Compares the confirmed answers before generation; warns about contradictions and decisions nobody has made. People settle or dismiss each warning |
| Requirement Engineer | Drafts stories, acceptance criteria, business rules, edge cases and NFRs |
| Quality Checker | Scores completeness, clarity, consistency, testability, rule coverage, stakeholder validation, NFR coverage; never approves |

The **orchestrator is deterministic workflow code**, not an LLM. It starts, routes and tracks
every requirement through the stages. Two gates sit between AI steps:

- **Human input gate** — stakeholders answer, comment and decide between analysis and generation.
- **Human approval gate** — authorised owners approve the baseline; nothing moves on without it.

See [ADR-0005](../adr/0005-initial-agent-set-and-deterministic-orchestrator.md).

## Design principle: AI suggests and drafts. People decide.

Every statement is always in one of three visible states:

| State | Example |
|---|---|
| AI suggestion | "Beneficiary changes probably need maker-checker." |
| Stakeholder-confirmed | Business owner confirms the policy, with name and date. |
| Approved decision | Part of the versioned baseline; any change reopens approval. |

An assumption is never silently treated as a confirmed requirement.

## Stakeholders: the right people, not everyone every time

| Stakeholder | Contributes |
|---|---|
| Product Owner | Objective, scope, priority |
| Business Analyst | Documentation, business rules |
| End users / Operations | Real journeys, pain points |
| Solution Architect | Constraints, integrations |
| Tech Lead | Feasibility, dependencies |
| QA Engineer | Test scenarios, edge cases, acceptance criteria |
| UI/UX Designer | Screens, usability |
| Security | AuthN/AuthZ, data protection |
| Compliance / Risk | Regulation, audit, policy |
| DevOps | Monitoring, availability |
| Data team | Ownership, retention, migration |

The platform suggests stakeholders by impact, driven by the requirement-type template:

- *UI text change* → PO, BA, QA
- *Beneficiary management* → PO, BA, Architect, QA, Security, Operations
- *Payroll integration* → all of the above + Compliance, Banking Ops, external partners

## Integrations: approve here, execute in a delivery tool

> Jira was removed on 2026-12-20 and no replacement is chosen yet. This section describes the
> intended pattern for whichever tool comes next.

| Integration | Purpose | When |
|---|---|---|
| Document upload | Import BRDs and specs | MVP |
| Delivery tool (to be chosen) | Import work items; create approved epics and stories | Later |
| GitHub | Repository docs for technical context | Later |
| Teams | Notifications, collaboration | Later |
| Figma | Link requirements to designs | Later |
| Confluence | Existing policies and specs | Later |

**One requirement, no duplicates:** submitted in the platform → AI analyses, stakeholders add
input → stakeholders approve → platform creates the epic and stories in the tool → their IDs stored and
linked → later phases read the approved baseline. An issue already linked to a requirement cannot
be imported twice.

## MVP scope: build twelve things first

1. Submission form
2. Document upload
3. AI requirement analysis
4. Clarification questions
5. Stakeholder assignment
6. Comments and responses
7. Stories + acceptance criteria generation
8. Functional + NFR generation
9. Quality checks
10. Review and approval
11. Version history
12. Delivery tool sync on approval (later)

**Deferred:** meeting transcription, advanced Figma integration, repo-wide impact analysis,
greenfield app generation.

## Approval gate (example conditions)

- All mandatory questions answered
- All required reviews approved
- No unconfirmed AI drafts
- Quality score at or above the template minimum (e.g. 80)
- Every story has acceptance criteria
- Trace links complete (REQ → US → AC)

Approval requires a **named person with two-factor authentication**. AI never approves.

## Templates and policies

Per requirement type (new feature, API integration, UI enhancement, bug fix), a versioned template
defines (the payment / payroll and regulatory change templates were retired on 2026-12-27):

- Mandatory sections (e.g. business objective, user roles, approval/maker-checker, limits,
  audit & compliance, failure handling)
- Mandatory stakeholders and the approval rule (e.g. PO + Compliance + Security)
- Question bank and minimum quality score
- **AI authority** — what AI may do on its own, e.g.:

| AI action | Default |
|---|---|
| Suggest stakeholders for each requirement | Allowed (recommended) |
| Draft clarification questions; send after BA review | Allowed (recommended) |
| Assign reviewers automatically | Off — needs CTO decision |
| Move requirements between stages without a person | Off — not recommended |

See [ADR-0006](../adr/0006-human-in-the-loop-and-ai-authority.md).

## UI reference

The 24 mock screens are indexed in [mocks/README.md](mocks/README.md). The image files are kept
in the team's document store, not in this repository.
