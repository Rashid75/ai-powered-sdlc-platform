# Product Vision

## The problem

AI can now write code and tests quickly. If the requirements it works from are vague,
incomplete or wrong, AI builds the wrong thing — fast. In a regulated fintech the cost is
higher still: missing approval rules, limits, audit or security requirements become findings
in UAT, production or an audit.

## What we are building

An AI-powered SDLC platform where **specialised AI agents** and **people with clear roles**
work together through the lifecycle:

1. Requirement Engineering *(Module 1 — first)*
2. Stakeholder Engagement
3. Solution Design
4. Development
5. Testing and Quality Assurance
6. Deployment
7. Maintenance

Each phase produces an **approved, traceable artifact** that the next phase consumes.

## End-to-end flow (target)

```
Req specs ─► UI/UX prototype? ─► PE approval ─► AI development ─► PE code review
   │            (if UI needed)                  (from REQ + UI)
   │                                                   │
   └──────────── acceptance criteria ──────────► AI writes & runs tests ─► PE reviews report
                                                                              │
                                                     UAT by users ◄── deploy ◄┘ (pass)
                                                          │
                                                          ▼
                                                  Production release
```

The approved requirement baseline is an input to three later steps — development, test
generation and test execution — which is why the Requirement Phase comes first.

The development phase is expected to work spec-first (for example with a project
"constitution" or a spec-driven toolkit). To be confirmed with the engineering team before
Stage 8; it affects the handoff format, so the baseline must be exportable as **structured
data**, not only as a PDF.

## Principles

| Principle | Meaning |
|---|---|
| Human in the loop | AI suggests and drafts; named people confirm and approve. |
| Provenance | Every statement shows where it came from and who confirmed it. |
| Traceability | Requirement → story → acceptance criterion → test → issue → code. |
| Provider independence | Switching AI provider or model is configuration, not a rewrite. |
| Gradual automation | Start with AI assistance; extend AI authority only after validation. |
| Integrate, don't replace | The delivery tool stays the execution tracker (to be chosen); Confluence, Teams and GitHub are integrated. |
| Measured value | Success is shown with metrics against baselines, not assumed. |

## Lessons from the industry benchmark

Four established AI-SDLC platforms were reviewed (Thoughtworks, HCLTech, Publicis Sapient,
GitLab). Lessons we apply:

1. **Start with a clear problem** — incomplete requirements causing rework.
2. **Build shared project knowledge** — requirements, rules, architecture, standards in one context.
3. **Keep humans involved** — approval for important decisions and deliverables.
4. **Use specialised agents** — each with one clear responsibility.
5. **Maintain traceability** — requirements to designs, tasks, code and tests.
6. **Integrate existing tools** — a delivery tool, GitHub, documentation.
7. **Make agents reusable** — reusable agents, prompts, templates and workflows.
8. **Measure AI quality** — accuracy and usefulness of AI output.
9. **Control AI costs** — model choice by task, caching, usage limits.
10. **Introduce automation gradually** — increase autonomy only after validation.

Most often left too late: 8 (measuring quality) and 9 (controlling cost). The design therefore
records the data needed for both from the start.

## Expected challenges

| Challenge | Response in the design |
|---|---|
| Incomplete requirements | Stakeholder clarification, template checklists, approval gate |
| Plausible but wrong AI output | Statement-level accept/reject, confirmation states, human approval |
| Losing context across stages | Project knowledge base; structured handoff package |
| Agent coordination | Standard input/output schemas; deterministic orchestrator |
| Security and privacy | Access control, approved models, data protection, prompt-injection defences |
| Integration complexity | Start with document upload; add a delivery tool later; expand gradually |
| AI cost | Task-based model selection, caching, limits, per-task cost tracking |
| Adoption | Involve real BAs, POs and developers in early pilots |
| Measuring success | Quality, rework, time saved and adoption — not speed alone |

## Success metrics

Baselines must be captured from current projects **before** the pilot. No productivity gain is
assumed in advance.

| Area | Measure |
|---|---|
| Requirements | Time to prepare approved requirements |
| Requirements | Number of missing requirements identified |
| Development | Time to complete development tasks |
| Testing | Test-case coverage and defect detection |
| Quality | Acceptance rate of AI-generated output |
| Rework | Changes needed after AI generation |
| Cost | AI cost per completed task |
| Adoption | Active users and repeat usage |

## Reference standards (design references, not certification claims)

ISO/IEC 42001 (AI management), ISO/IEC 23894 (AI risk), ISO/IEC 42005 (AI impact assessment),
NIST AI RMF, ISO/IEC 27001 (information security), OWASP Top 10 for LLM Applications,
ISO/IEC/IEEE 29148 (requirements engineering), ISO/IEC 25010 (software product quality).

## Source material

Summarised from internal decks *"Industry Benchmark: Building an AI-Powered SDLC Framework"* and
*"AI SDLC – Requirement Phase"* (December 2026), and the team's end-to-end workflow whiteboard.
The source files are kept in the team's document store, not in this repository.
