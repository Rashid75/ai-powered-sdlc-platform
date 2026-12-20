# ADR-0005: Four initial agents and a deterministic orchestrator

- **Status:** Accepted
- **Date:** 2026-12-15
- **Phase:** 1.1

## Context

The master instructions list eight Requirement Engineering agents (Requirement Analyst,
Clarification, User Story, Acceptance Criteria, Business Rules, Requirement Validation,
Requirement Consolidation, Stakeholder Analysis). The Requirement Phase proposal recommends
starting with four focused agents and keeping routing out of the LLM. Each extra agent adds
prompts to maintain, evaluation work, model calls and cost.

## Decision

1. Start with four agents:

   | Agent | Covers (from the eight-agent list) |
   |---|---|
   | Requirement Analyst | Requirement Analyst, Clarification (question drafting) |
   | Stakeholder Analyst | Stakeholder Analysis |
   | Requirement Engineer | User Story, Acceptance Criteria, Business Rules, (draft) Consolidation |
   | Quality Checker | Requirement Validation |

2. The **orchestrator is deterministic workflow code** in the `workflows` module. It decides which
   agent runs next based on stage, status and gate conditions. No LLM makes routing or approval
   decisions.
3. The Agent Framework (Stage 5) must allow splitting an agent into finer agents later by
   registering new agent definitions and updating workflow configuration — without changing
   business logic.

## Consequences

- Fewer prompts and evaluations to maintain; lower cost per requirement.
- Predictable, auditable workflow behaviour.
- If one agent's output quality is weak in a specific area (for example acceptance criteria),
  that capability can be split out into its own agent, guided by evaluation results.

## Alternatives considered

- **Eight agents from the start:** finer responsibility, but more cost, coordination and evaluation
  effort before we know where quality problems actually occur.
- **LLM-based orchestrator:** flexible, but non-deterministic routing is hard to audit and test in
  a regulated environment.

## Update 2026-12-20

The Answer Checker replaces the Stakeholder Analyst. Template rules already choose stakeholders
(predictably, at no cost), so the agent now does only what rules cannot: it compares the confirmed
answers and warns about contradictions and decisions left open. Its warnings never block approval;
a person settles or dismisses each one with a reason. The template flag `suggest_stakeholders`
stays in stored templates but no agent uses it.
