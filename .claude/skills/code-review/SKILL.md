---
name: code-review
description: Reviews a diff, branch or pull request in this repository for bugs, scope, module boundaries, compatibility, tests and maintainability, with ranked findings by file and line. Advisory and read-only unless the user authorises fixes.
when_to_use: Use when asked to review code, a diff, a commit, a branch or a pull request, or to check a change before committing or merging. For a dedicated security or privacy review use security-review; for running checks use testing-verification.
argument-hint: "[diff, commit, branch or pull request]"
disallowed-tools: Edit Write NotebookEdit
---

# Code review

Say whether the change is correct, fits this codebase and is safe to merge. **Do not modify files**, by any
tool, unless the user explicitly authorises fixes for named findings. A person decides whether to merge.

Make authorised fixes in a later turn: file edits are blocked for the turn in which this skill runs.

## Inputs

- What to review. Default: the uncommitted changes, including new files; if there are none, the branch
  compared with `main`. Request: $ARGUMENTS
- The approved plan, requirement or pull request description, if there is one.

## Workflow

1. **Understand the intent.** Read the plan or description. If there is none, state the intent you inferred.
2. **Read the whole diff**, then the surrounding code and callers. A diff alone hides broken callers.
3. **Check, in this order:**
   1. **Correctness:** edge cases, empty and failed states, transactions, concurrency, time zones.
   2. **Scope:** everything traces to the intent; no unrelated changes; nothing promised is missing.
   3. **Architecture:** boundaries, layers and reuse, as in CLAUDE.md sections 3 to 9.
   4. **Compatibility:** API fields, contracts, stored data, migrations up and down.
   5. **Security basics:** permission, audit, input limits, secrets. Recommend `security-review` when the
      change touches an area that skill lists.
   6. **Tests:** they would fail if the change were wrong, and cover the refusal paths.
   7. **Clarity:** names, comments, dead code, documentation.
4. **Try to disprove each finding** by reading the code that could already handle it. Drop it if it fails;
   mark it **unconfirmed** if it cannot be settled.
5. **Rank** what remains.

| Rank | Meaning |
|---|---|
| **Must fix** | Wrong behaviour, data loss, security problem or broken compatibility |
| **Should fix** | Likely to cause a problem, or breaks a CLAUDE.md rule |
| **Consider** | A worthwhile improvement; optional |

## Quality checks

- Each finding has a `path:line`, what goes wrong with which input, and a specific fix.
- Problems that existed before the change are listed separately and do not block it.
- Rules marked **(new code)** in CLAUDE.md are applied to new code only.
- No comments on formatting that Ruff or ESLint already checks.
- Finding nothing is a valid result. Do not add minor points to look thorough.
- Test results are quoted only if they were run; otherwise say "tests not run".

## Stop and ask when

- the intent or a business rule is unclear and the verdict depends on it;
- the change needs an approval under CLAUDE.md section 16 and there is no sign of one;
- the user wants comments posted to a pull request: show them first and wait for a yes.

## Output

1. **Recommendation:** ready to merge, ready after fixes, or not ready, with one sentence why
2. **Findings**, most important first
3. **Existing problems noticed**, outside this change
4. **What was reviewed**, what was not, and whether tests were run

Put unfixed security weaknesses in chat only, never in a public pull request comment.
