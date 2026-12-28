---
name: codebase-analysis
description: Read-only analysis of how existing functionality in this repository works and what a change would affect. Traces a feature from screen to API, service, database, AI and tests, and separates confirmed facts from assumptions.
when_to_use: Use when asked how something works, where it lives, what depends on it, whether it already exists, or what a proposed change would affect, and before planning a non-trivial change. Not for reviewing a diff (code-review) or designing a change (implementation-planning).
argument-hint: "[feature, module, file or question]"
disallowed-tools: Edit Write NotebookEdit
---

# Codebase analysis

Explain what the code does today, with evidence. **Read-only:** change nothing, by any tool. That
includes shell commands that write files, change git state, run migrations or alter data.

## Inputs

- The feature, module, file or question to analyse. Request: $ARGUMENTS
- Optional: the change being considered, so the impact can be assessed.

## Workflow

1. **Set the scope.** Restate the question in one or two sentences and say what is out of scope.
2. **Read the intent.** Read the CLAUDE.md sections that apply, then the relevant domain model, ADR and
   `docs/implementation` file. Treat documents as claims to check, not as proof.
3. **Find the entry points.** Search for the screen, route, contract or job. Look for existing code that
   already does what is being asked.
4. **Trace the flow** through the layers that apply:
   - screen → `shared/api/endpoints.ts` → `api.py` → `service.py` → `models.py` and migrations;
   - permission checks, audit events, transactions and background work;
   - AI steps: task and step, context sent, output model, what is stored and who confirms it.
5. **Find the dependants.** Who imports the module's `contracts.py`, calls the endpoint, uses the type or
   reads the table? Which tests describe the behaviour?
6. **Check the claims.** Open the code behind every statement. When documents and code disagree, report
   both and say which one runs.

For a wide search, delegate the searching and keep the conclusions; verify key findings yourself.

## Quality checks

- Every fact has a `path:line` reference. Anything without one is listed as an assumption.
- "Not found" says what was searched. Absence from one search is not proof.
- Business rules are quoted from code or documents, never inferred from names.
- Nothing changed: `git status --short` is the same before and after.

## Stop and ask when

- the request has more than one reasonable meaning and the answer would differ;
- code, documents and the request conflict on a business rule;
- the answer needs real data, secrets, `.env` files or a repository that was not provided.

## Output

1. **Answer** in two or three sentences.
2. **How it works today:** the flow, with references.
3. **Confirmed facts** and **assumptions**, listed separately.
4. **Impact and dependants**, if a change is being considered.
5. **Risks and inconsistencies** found.
6. **Open questions**, each with who can answer it.

Suggest `implementation-planning` as the next step only when a change is wanted. Do not design it here.
Report unfixed security weaknesses in chat only: this repository is public.
