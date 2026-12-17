# ADR-0006: Human in the loop and configurable AI authority

- **Status:** Accepted
- **Date:** 2026-12-15
- **Phase:** 1.1

## Context

AI output can look correct and still be wrong. In banking, an assumption silently treated as a
requirement (for example about maker-checker or limits) can become a control failure. Regulators
and auditors expect clear ownership: who advised, who executed, who approved.

## Decision

1. **Roles are explicit:**
   - **AI = advisory.** Agents produce suggestions, drafts, scores and proposed resolutions.
   - **Platform = execution.** Deterministic services store data, run workflows and sync systems.
   - **Humans = approval.** Named, authenticated people confirm items and sign off baselines.
2. Every requirement item carries a visible confirmation state
   (`ai_suggestion → stakeholder_confirmed → approved`) and source references.
3. **AI never approves.** Sign-off requires a named user with MFA, in a role the template allows.
4. What AI may do without a person is configured per template as **AI authority**, defaulting to:

   | AI action | Default |
   |---|---|
   | Suggest stakeholders | On |
   | Draft clarification questions (sent after BA review) | On |
   | Assign reviewers automatically | Off — requires CTO decision |
   | Move requirements between stages without a person | Off — not recommended |

5. Every AI action and every use of AI authority is written to the audit log with the agent,
   model, inputs reference, outputs reference and the human who accepted or rejected it.
6. Uploaded documents and imported issues are treated as **untrusted input**; AI output is
   validated against schemas and is never executed.

## Consequences

- Clear accountability for audit; AI output acceptance rate becomes measurable.
- Slightly more clicks for users; mitigated by bulk accept/reject and good defaults.
- AI authority can be extended gradually, with evidence, through configuration and approval.

## Alternatives considered

- **Fully automated generation and approval:** fastest, but unacceptable control risk.
- **Hard-coded AI permissions:** simpler, but every change needs a code release and blocks gradual
  automation.
