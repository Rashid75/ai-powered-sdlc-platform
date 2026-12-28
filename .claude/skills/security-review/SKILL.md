---
name: security-review
description: Security and data-protection review of a change or area of this repository, covering access control, audit, secrets, untrusted input, AI data flows and external calls, with evidence-based findings by severity. Advisory and read-only unless the user authorises fixes.
when_to_use: Use when asked for a security, privacy or compliance review, and before releasing a change that touches authentication, permissions, approvals, audit, secrets, uploads, webhooks, AI prompts or providers, repository access or external services. For general correctness use code-review.
argument-hint: "[diff, branch, module or feature]"
disallowed-tools: Edit Write NotebookEdit
---

# Security review

Find real weaknesses, prove them, and say how to fix them. **Do not modify files**, by any tool, unless the
user explicitly authorises fixes for named findings. This is advice: it does not approve a release or
certify compliance.

Make authorised fixes in a later turn: file edits are blocked for the turn in which this skill runs.

## Inputs

- What to review. Default: the uncommitted changes, or the branch compared with `main`. Request: $ARGUMENTS
- The intended behaviour and data classification, if known.

## Workflow

1. **Set the scope** and list the files. Include code that calls, or is called by, the change when a
   control depends on it.
2. **Map the data.** What comes in, who controls it, where it is stored, what leaves the platform and to
   whom.
3. **Check each area that applies** against CLAUDE.md sections 7 to 10 and 12:
   - **Access:** every read and write checks permission in the service, in the right project; no existence
     leaks; local sign-in stays local.
   - **Approvals:** MFA, maker-checker and second administrator cannot be skipped or self-approved.
   - **Audit:** every state change is recorded, without secrets or document contents.
   - **Secrets:** nothing in code, logs, database, tests, errors or the frontend; allowed hosts respected.
   - **Untrusted input:** size limits, safe parsing, injection into SQL, HTML, paths, prompts and exports.
   - **AI:** gateway only, classification respected, least data sent, output validated, a person confirms.
   - **External calls:** https, fixed or allowed hosts, timeouts, redirects, cross-border transfer.
   - **Database and dependencies:** least privilege, data loss, new packages.
4. **Prove each finding.** Follow the path from attacker-controlled input to effect, and look for a control
   elsewhere that already prevents it. If that cannot be settled by reading, mark it **unconfirmed**.
5. **Rate it** by realistic impact and ease of use, not by category.

| Severity | Meaning |
|---|---|
| **Critical** | Data exposure, bypassed approval or takeover, with little effort |
| **High** | Serious harm under realistic conditions |
| **Medium** | Limited harm, or needs unusual conditions |
| **Low** | Hardening or defence in depth |

## Quality checks

- Each finding has a `path:line`, a concrete scenario, the impact and a specific fix.
- Weaknesses that existed before the change are listed separately from those it introduces.
- Areas checked with no finding are named, and so are areas not checked.
- Regulations are cited only when the requirement is known; otherwise "confirm with Compliance".
- No secret value is ever shown. Report where it is and advise replacing it.

## Stop and ask when

- a live secret or real customer data is found: report it at once;
- proving an issue would need an attack on a running or shared system, or real data;
- a risk needs accepting: name the decision and the role that owns it. Never accept it yourself.

## Output

1. **Summary:** overall risk and the most important action
2. **Findings**, most severe first
3. **Checked with no finding**, and **not checked**
4. **Risk & Controls Note:** regulatory and data protection, security, data residency, required controls or
   approvals, residual risk

Report in chat only. This repository is public: do not put unfixed weaknesses in files, commits, issues or
pull requests.
