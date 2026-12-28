---
name: implementation-planning
description: Produces an implementation plan for a change in this repository, covering scope, affected files, database, API, security, tests, rollout and rollback, then waits for a person to approve it. Does not modify source code.
when_to_use: Use when asked to plan, design, propose or scope a feature, fix or refactor, and before any change that CLAUDE.md section 16 says needs approval. Not needed for small, clear fixes. Not for writing the code (feature-development).
argument-hint: "[change to plan]"
disallowed-tools: Edit Write NotebookEdit
---

# Implementation planning

Turn a requirement into a plan a person can approve and someone else could build. **Do not modify source
code**, by any tool, or start building. The plan is delivered in chat.

## Inputs

- The change and why it is needed. Request: $ARGUMENTS
- Acceptance criteria, if there are any.
- Findings from `codebase-analysis`. If the area has not been analysed, do that work first.

## Workflow

1. **Confirm the need.** State the goal, the users affected, what is in and out of scope, and how success
   will be recognised.
2. **Establish the facts.** List what the code does today, with references. List assumptions separately.
3. **Look for reuse.** Name the existing component, service, contract or gateway step to extend. Explain
   any case where something new is really needed.
4. **Choose the approach.** Prefer the smallest change that fits the current pattern. Show an alternative
   only when there is a real trade-off, and recommend one.
5. **Work through the effects**, writing "none" where there are none:
   - modules, contracts and boundaries;
   - database: migration, existing data, downgrade;
   - API and frontend: backward compatibility, types, empty, loading and error states;
   - AI: task and step, context, output model, prompt version, human confirmation;
   - security: permissions, audit, data classification, external calls;
   - tests, documentation, rollout and rollback.
6. **Break it into steps** that each leave the system working and can be checked on their own.
7. **Mark the approvals.** List every item that CLAUDE.md section 16 says needs human approval.

## Quality checks

- Every file named exists, or is marked **new**.
- Every acceptance criterion maps to a step and a test.
- No invented rule, limit, regulation, library or command.
- Nothing is included that the request does not need. Other problems noticed are listed separately.

## Stop and ask when

- a business rule, limit or owner decision is missing: ask, or mark the plan as blocked on it;
- two approaches have materially different cost, risk or user impact;
- the change conflicts with an ADR, a boundary rule or a security control.

## Output

1. **Goal and scope**
2. **Confirmed facts** and **assumptions**
3. **Approach**, with alternatives only if they matter
4. **Steps:** a numbered table of step, files, and how it is checked
5. **Effects** from step 5 of the workflow
6. **Tests** to add or change
7. **Risks and rollback**, ending with a Risk & Controls Note
8. **Approvals needed** and **open questions**

End by asking for approval of this plan, then stop. If the plan changes afterwards, show what changed and
ask again.
