# ADR-0004: Bring identity and collaboration forward

- **Status:** Accepted
- **Date:** 2026-12-15
- **Phase:** 1.1

## Context

The original roadmap placed user management, roles, membership and stakeholder features in
Stage 6, and document ingestion and integrations in Stage 7. The Requirement Phase MVP (see
[requirement-phase.md](../product/requirement-phase.md)) needs stakeholder assignment, comments,
review, approval with MFA, version history, document upload and Jira sync. Without real users,
the clarification, review and approval flows cannot work, and the MVP would only be usable after
Stage 7.

## Decision

Resequence the roadmap ([roadmap.md](../roadmap.md)):

1. Stage 2 adds **2.5 Templates and policies (basic)**, because intake checklists and mandatory
   stakeholders depend on templates.
2. New **Stage 3 — Identity and Collaboration Foundation**: users and roles, project membership,
   authentication via the organisation's IdP (OIDC, MFA enforced by the IdP), audit event log,
   comments and mentions.
3. AI Provider Management becomes Stage 4; Agent Framework becomes Stage 5.
4. **Stage 6 — Requirement Phase MVP** delivers the twelve "build first" capabilities, including
   document upload and Jira sync.
5. Stage 7 keeps advanced items (knowledge base, workshops, traceability matrix, change impact,
   Teams/Confluence/Figma, metrics dashboard). Stage 8 keeps production hardening and other SDLC
   phases.

## Consequences

- The MVP is usable end to end at the end of Stage 6.
- The audit log exists before any AI feature, so AI actions are recorded from the first day.
- Phase 3.3 depends on IT approval to register the application with the organisation's IdP.
- Full RBAC hardening, SSO edge cases and access reviews remain in Stage 8.1.

## Alternatives considered

- **Keep the original order with a fake "current user":** faster to the first AI demo, but
  collaboration and approval would be built on assumptions and reworked later.
- **Build a local username/password store:** avoids an IdP dependency, but adds credential storage
  and MFA implementation risk that the organisation's IdP already handles.
