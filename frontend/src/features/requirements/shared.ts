import { endpoints } from '../../shared/api/endpoints';
import { ApiError } from '../../shared/api/errors';
import type { AgentRun, Requirement } from '../../shared/api/types';

export const STAGES = [
  'intake',
  'ai_analysis',
  'stakeholders',
  'discovery',
  'consolidation',
  'generation',
  'validation',
  'approval',
  'handoff',
];

/** Stage names as the mocks show them, and the workspace view each stage opens. */
export const STAGE_LABELS: Record<string, string> = {
  intake: 'Intake',
  ai_analysis: 'AI analysis',
  stakeholders: 'Stakeholders',
  discovery: 'Elicitation',
  consolidation: 'Consolidate',
  generation: 'Generate',
  validation: 'Validate',
  approval: 'Approve',
  handoff: 'Handoff',
};

/** One line under each stage's title: what happens on this screen. */
export const STAGE_PURPOSE: Record<string, string> = {
  intake: 'The requirement as submitted, its details and source documents.',
  ai_analysis: 'AI flags gaps, ambiguities, risks and assumptions. Each one is a suggestion until a person reviews it.',
  stakeholders: 'Who must be involved, and which questions go to whom.',
  discovery: 'Each assignee answers and sends it for review; others reply; the requirement owner confirms one final answer per question.',
  consolidation: 'Confirmed answers in one view. Conflicts are decided and the reason recorded.',
  generation: 'User stories, NFRs, rules and edge cases drafted from the confirmed answers, confirmed one by one.',
  validation: 'Reviewers check the package against the template and the quality bar.',
  approval: 'Sign-off by the approval roles, with multi-factor authentication.',
  handoff: 'The approved baseline, ready for delivery.',
};

/** The screen each stage opens (one screen per stage, as in the mocks). */
export const STAGE_VIEW: Record<string, string> = {
  intake: 'intake',
  ai_analysis: 'analysis',
  stakeholders: 'stakeholders',
  discovery: 'discovery',
  consolidation: 'consolidate',
  generation: 'generate',
  validation: 'validate',
  approval: 'approve',
  handoff: 'handoff',
};

/** Supporting views that are not stages; they sit in the header's "More" menu. */
export const MORE_VIEWS: [string, string][] = [
  ['documents', 'Source documents'],
  ['items', 'All requirement items'],
  ['ai', 'AI assistant runs'],
  ['versions', 'Versions & changes'],
];

/** Older links (notifications, bookmarks) keep working. */
export const VIEW_ALIASES: Record<string, string> = {
  overview: 'intake',
  questions: 'discovery',
  approval: 'approve',
};

export const viewStage = (view: string) =>
  Object.entries(STAGE_VIEW).find(([, v]) => v === view)?.[0];

/** What each kept stakeholder does in the business requirement phase. */
export const RESPONSIBILITY_LABELS: Record<string, string> = {
  approve: 'Approve',
  input: 'Input',
  review: 'Review',
};

/** Role checklists for the review round (mock 18). Ticked items are stored with the decision. */
export const ROLE_CHECKLIST: Record<string, string[]> = {
  product_owner: [
    'Scope matches the business objective',
    'Priorities and out-of-scope items are right',
    'Stories describe real user value',
  ],
  compliance_officer: [
    'Regulatory obligations (SAMA, PDPL and equivalents) are covered',
    'Audit trail requirements are stated',
    'Data retention and residency are addressed',
  ],
  security: [
    'Authentication and authorisation rules are stated',
    'Sensitive data is protected (masking, encryption)',
    'Fraud and abuse cases are covered',
  ],
  qa_engineer: [
    'Every story has testable acceptance criteria',
    'Edge cases and failure paths are covered',
    'NFR targets are measurable',
  ],
  solution_architect: [
    'Affected systems and integrations are named',
    'Technical constraints are realistic',
  ],
};

export const checklistFor = (role: string) =>
  ROLE_CHECKLIST[role] ?? ['The requirement is clear, complete and testable'];

export interface TabProps {
  req: Requirement;
  onChanged: () => void;
  /** Whether the signed-in user holds a permission in this requirement's project. Controls are
   * hidden without it; the API enforces every rule regardless. */
  can: (permission: string) => boolean;
  /** Tell the page that questions changed (the stepper locks later stages until all are confirmed). */
  onQuestionsChanged?: () => void;
  /** Nobody but the owner could review it, so sending it for review would be refused. */
  noReviewer?: boolean;
}

/** Elicitation is complete only when every question is confirmed (or closed). Until then the
 * stages after it are locked; the API enforces the same rule on every forward move. */
export function unconfirmedCount(questions: { status: string }[]): number {
  return questions.filter((q) => q.status !== 'confirmed' && q.status !== 'closed').length;
}

export function lockedByElicitation(stage: string, unconfirmed: number): boolean {
  return unconfirmed > 0 && STAGES.indexOf(stage) > STAGES.indexOf('discovery');
}

/** A stage after the requirement's current stage stays locked until the current stage's required
 * step moves it forward. Two stages open early because their step happens on them: AI analysis
 * (it is run there, right after intake) and Handoff (handed off there once the baseline is locked). */
export function lockedByProgress(stage: string, req: { stage: string; is_locked: boolean }): boolean {
  if (STAGES.indexOf(stage) <= STAGES.indexOf(req.stage)) return false;
  if (req.stage === 'intake' && stage === 'ai_analysis') return false;
  if (req.stage === 'approval' && stage === 'handoff' && req.is_locked) return false;
  return true;
}

/** Move the requirement forward to `stage` when it is behind it (an audited workflow transition
 * with a reason). Never moves backwards and never reaches approval or handoff: those need
 * review and sign-off. */
export async function advanceTo(
  req: Requirement,
  stage: string,
  reason: string,
  move: (id: string, toStage: string, reason: string) => Promise<unknown>,
) {
  if (STAGES.indexOf(req.stage) < STAGES.indexOf(stage) && STAGES.indexOf(stage) < 7) {
    await move(req.id, stage, reason);
  }
}

/** Start an agent and wait until it has finished. Throws `${failed}: <why>` when it fails. */
export async function runAgentToEnd(reqId: string, agentKey: string, failed: string): Promise<AgentRun> {
  let run = await endpoints.runAgent(reqId, agentKey);
  while (['queued', 'running'].includes(run.status)) {
    await new Promise((done) => window.setTimeout(done, 1500));
    run = await endpoints.agentRun(run.id);
  }
  if (run.status !== 'succeeded') {
    throw new ApiError(0, 'agent_failed', `${failed}: ${run.error ?? 'no reason given'}`, null, null);
  }
  return run;
}

/** Start the Requirement Analyst and wait (up to a minute) so the user lands on its result. Never
 * throws: the analysis screen shows the run's state, including a failure, and keeps polling. */
export async function analyseAndWait(reqId: string): Promise<void> {
  try {
    const run = await endpoints.runAgent(reqId, 'requirement_analyst');
    for (let i = 0; i < 60 && ['queued', 'running'].includes((await endpoints.agentRun(run.id)).status); i++) {
      await new Promise((resolve) => window.setTimeout(resolve, 1000));
    }
  } catch {
    // Shown on the analysis screen.
  }
}

/** Why a requirement cannot be deleted, or null when it can. Mirrors the server rule. */
export function deleteBlocker(req: Pick<Requirement, 'status' | 'is_locked'>): string | null {
  if (req.status === 'approved' || req.is_locked) return 'An approved baseline is changed through a change request, not deleted.';
  if (req.status === 'in_review') return 'It is awaiting review or sign-off; request changes first.';
  return null;
}
