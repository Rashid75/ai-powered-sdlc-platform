/** The roles people take in the business requirement phase (as the API's phase roles), plus the
 * project manager who looks after the project. Other specialists join in later phases. */
export const PHASE_ROLES = [
  'product_owner',
  'business_analyst',
  'compliance_officer',
  'security',
  'solution_architect',
  'qa_engineer',
] as const;
export const MEMBER_ROLES: readonly string[] = ['project_manager', ...PHASE_ROLES];

/** What each role is for, in one line. The permissions themselves are in the API's permissions.py. */
export const ROLE_HELP: Record<string, string> = {
  project_manager: 'Manages the project and its members. Can create requirements.',
  product_owner: 'Decides scope and signs off requirements. Can also manage the project.',
  business_analyst: 'Writes requirements, runs the AI analysis and sends the questions.',
  compliance_officer: 'Answers and approves on regulation and data protection.',
  security: 'Answers and approves on access, data protection and fraud.',
  solution_architect: 'Answers questions about systems and integrations.',
  qa_engineer: 'Reviews that requirements can be tested.',
};

/** Roles that sign off every kind of requirement but fewer than two people hold. The owner of a
 * requirement cannot sign it off, so one person is not enough if they also own requirements. */
export function signOffGaps(
  templates: { approval_roles: string[] }[], people: { name: string; roles: string[] }[],
): { role: string; only: string | null }[] {
  const always = (templates[0]?.approval_roles ?? []).filter((r) => templates.every((t) => t.approval_roles.includes(r)));
  return always.flatMap((role) => {
    const holders = people.filter((p) => p.roles.includes(role));
    return holders.length < 2 ? [{ role, only: holders[0]?.name ?? null }] : [];
  });
}

const BY_TITLE: [RegExp, string][] = [
  [/project manager/i, 'project_manager'],
  [/product owner/i, 'product_owner'],
  [/business analyst/i, 'business_analyst'],
  [/compliance/i, 'compliance_officer'],
  [/security/i, 'security'],
  [/solution architect/i, 'solution_architect'],
  [/\bqa\b|tester|quality/i, 'qa_engineer'],
];

/** The role a job title suggests: only a starting choice, shown to the manager before saving. */
export function suggestedRoles(jobTitle: string | null | undefined): string[] {
  const found = BY_TITLE.find(([re]) => re.test(jobTitle ?? ''));
  return found ? [found[1]] : [];
}

export const initials = (name: string) => name.split(/\s+/).slice(0, 2).map((w) => w.charAt(0)).join('').toUpperCase();
