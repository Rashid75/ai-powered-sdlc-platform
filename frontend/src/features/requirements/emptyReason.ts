import type { Question } from '../../shared/api/types';
import { looksLikePlaceholder } from './answerRules';

/** The template sections whose questions feed each item type. */
const FEEDS: Record<string, string[]> = {
  user_story: ['user_journeys', 'user_roles'],
  acceptance_criterion: ['user_journeys'],
  functional_requirement: ['user_journeys', 'scope', 'screens', 'interface_contract'],
  nfr: ['nfrs', 'security', 'accessibility'],
  constraint: ['regulation', 'audit_compliance', 'controls', 'data_mapping'],
  edge_case: ['failure_handling', 'user_journeys'],
  business_rule: ['business_rules', 'limits'],
};

export const unusable = (questions: Question[]) =>
  questions.filter((q) => q.status === 'confirmed' && looksLikePlaceholder(q.final_answer ?? ''));

export interface EmptyReason { text: string; questions: Question[] }

/** Why the AI probably wrote nothing of this type, from the questions meant to feed it. */
export function emptyReason(type: string, questions: Question[]): EmptyReason {
  const live = questions.filter((q) => q.status !== 'closed');
  const related = live.filter((q) => q.section && FEEDS[type]?.includes(q.section));
  const bad = unusable(related);
  if (bad.length > 0) {
    return {
      text: `${bad.map((q) => `${q.key} has no usable answer (“${(q.final_answer ?? '').trim().slice(0, 40)}”)`).join('; ')}. Reopen it, get a real answer, then press Regenerate.`,
      questions: bad,
    };
  }
  const waiting = related.filter((q) => q.status !== 'confirmed');
  if (waiting.length > 0) {
    return { text: `${waiting.map((q) => q.key).join(', ')} not confirmed yet. Confirm the answer, then press Regenerate.`, questions: waiting };
  }
  if (related.length === 0) {
    return { text: 'No question was asked about this, so the AI had nothing to work from. Ask one in Elicitation, or add the item yourself.', questions: [] };
  }
  return { text: `The AI found nothing for this in the confirmed answers (${related.map((q) => q.key).join(', ')}). Press Regenerate to try again, or add the item yourself.`, questions: [] };
}
