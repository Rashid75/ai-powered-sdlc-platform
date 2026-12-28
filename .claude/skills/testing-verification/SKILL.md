---
name: testing-verification
description: Runs the relevant tests and checks for a change in this repository and reports each one as Passed, Failed, Skipped or Not run, with the command as evidence. Finds gaps in test coverage. Does not fix code.
when_to_use: Use when asked to test, verify, validate or confirm that something works, to check whether a change is ready, or to investigate failing tests. Not for judging code quality (code-review).
argument-hint: "[change, feature or test area]"
---

# Testing and verification

Find out what is true and report it. An expectation is not a result. Do not change source, tests or
settings to get a pass: report the problem and propose the fix.

## Inputs

- The change or feature to verify. Default: the uncommitted changes. Request: $ARGUMENTS
- Expected behaviour: the plan, requirement or acceptance criteria.

## Workflow

1. **Define what must be true.** Turn the expected behaviour into a short list of statements to check.
2. **Choose the checks** from CLAUDE.md section 15. Start with the tests nearest the change, then run the
   full checks for each part changed, frontend or backend.
3. **Check the setup.** Backend tests need the local database container. If it is down, say so and ask
   before starting it.
4. **Run and read.** Record the command, exit status and counts of passed, failed and skipped. Read the
   output; piping it can hide a failing exit status.
5. **Investigate each failure.** Re-run it alone, then decide: caused by the change, already failing,
   environment, or unstable. Say what supports that. A pass on re-run is "unstable", not "fixed".
6. **Look for gaps.** Compare the list from step 1 and CLAUDE.md section 11 with the tests that exist.
7. **Check behaviour the tests cannot show**, such as a screen or migration, on synthetic data, or mark it
   Not run.

## Result words

| Word | Use only when |
|---|---|
| **Passed** | The command ran in this session, on the current code, and its output was read |
| **Failed** | It ran and failed. Give the message and the likely cause |
| **Skipped** | The runner skipped it. This is never a pass; explain why it was skipped |
| **Not run** | It was not executed. Give the reason |

Results from before the last code change are out of date: run again or mark **Not run**. Tests with a fake
AI prove the wiring, not the quality of AI output.

## Quality checks

- Every Passed or Failed has a command and counts.
- The skip count was read, not assumed to be zero.
- Conclusions drawn from reading code are labelled "from reading, not tested".

## Stop and ask when

- a check would touch anything but the local test database, call a real AI provider or external service,
  use real data, or cost money;
- expected behaviour is unclear, or a test and the requirement disagree;
- a failure can only be cleared by weakening a test or control.

## Output

1. **Verdict:** ready, not ready, or cannot tell, in one sentence
2. **Results:** a table of check, command, result and counts
3. **Failures**, with cause and proposed fix
4. **Coverage gaps**, with the tests to add
5. **Not verified**, and **assumptions**
