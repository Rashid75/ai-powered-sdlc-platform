/*
 * Free-text intake rules, run in the browser. Fixed keyword rules, not a model call: nothing typed
 * on the intake screen is sent to an AI provider until the person presses "Analyse with AI".
 */

export const TYPES: [string, string][] = [
  ['payment_workflow', 'Payment / payroll workflow'],
  ['new_feature', 'New feature'],
  ['api_integration', 'API / integration'],
  ['regulatory_change', 'Regulatory change'],
  ['ui_enhancement', 'UI enhancement'],
  ['bug_fix', 'Bug fix'],
];

/** First match wins: regulatory wording outranks the payment it applies to. */
const TYPE_RULES: [string, RegExp][] = [
  ['regulatory_change', /\b(regulat\w*|sama|cbuae|cbb|pdpl|aml|kyc|circular|compliance requirement)\b/i],
  ['payment_workflow', /\b(payments?|payroll|transfers?|standing orders?|beneficiar\w*|remittance|payees?|direct debit)\b/i],
  ['api_integration', /\b(api|apis|integration|integrate|webhooks?|endpoints?|third[- ]party)\b/i],
  ['bug_fix', /\b(bug|defect|broken|crash\w*|incorrect\w*|does not work|doesn't work)\b/i],
  ['ui_enhancement', /\b(ui|screen|layout|button|usability|dashboard design)\b/i],
];

export function guessType(text: string): string {
  return TYPE_RULES.find(([, re]) => re.test(text))?.[0] ?? 'new_feature';
}

export const CHECKS: { key: string; title: string; detail: string; re: RegExp }[] = [
  {
    key: 'who', title: 'Who needs it', detail: 'Users or roles involved',
    re: /\b(users?|customers?|clients?|corporates?|admins?|administrators?|approvers?|makers?|checkers?|staff|operations|treasury|merchants?|employees?|team|roles?)\b/i,
  },
  {
    key: 'what', title: 'What they need to do', detail: 'The action or capability',
    re: /\b(should|must|needs? to|able to|wants? to|can|allow\w*|lets?)\b/i,
  },
  {
    key: 'why', title: 'Why it matters', detail: 'Business objective or benefit',
    re: /\b(so that|so|in order to|because|to reduce|to avoid|to improve|to save|benefit|objective)\b/i,
  },
  {
    key: 'rules', title: 'Rules and limits', detail: 'Approvals, limits, conditions',
    re: /\b(approv\w*|limits?|maximum|minimum|max|min|only if|unless|threshold|cut-?off|at least|no more than|conditions?|rules?|must not|cannot)\b/i,
  },
];

export function descriptionCheck(text: string) {
  return CHECKS.map((c) => ({ ...c, found: c.re.test(text) }));
}

/** The title is optional: without one, the first sentence (shortened) becomes the title. */
export function titleFrom(title: string, description: string): string {
  const own = title.trim();
  if (own.length >= 3) return own.slice(0, 200);
  const first = description.trim().split(/(?<=[.!?])\s|\n/)[0]?.trim() ?? '';
  const short = first.length > 80 ? `${first.slice(0, 77).trimEnd()}…` : first;
  return short.length >= 3 ? short : 'Untitled requirement';
}
