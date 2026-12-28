import type { Member, Requirement, StakeholderOverview } from '../../shared/api/types';

export interface ReviewerProblem {
  /** No stakeholder other than the owner reviews: "Send for review" would be refused. */
  noReviewer: boolean;
  /** Approval roles that nobody but the owner holds: sign-off could not be requested. */
  uncovered: string[];
  /** Project members who could review but are not stakeholders yet. */
  addable: { member: Member; role: string }[];
  /** Members who could own it instead and leave someone else to review and sign off. */
  betterOwners: Member[];
}

const uncoveredFor = (ownerId: string, roles: string[], members: Member[]) =>
  roles.filter((r) => !members.some((m) => m.user_id !== ownerId && m.project_roles.includes(r)));

/** The owner never reviews or signs off their own requirement, so someone else must be able to.
 * The API enforces the same rules when it is sent; this says so before that. */
export function reviewerProblem(
  req: Pick<Requirement, 'owner_id'>, view: StakeholderOverview, members: Member[],
): ReviewerProblem | null {
  const roles = view.approval_roles ?? [];
  const assigned = view.assignments.filter((a) => a.status === 'assigned');
  const reviewers = assigned.filter((a) => a.responsibility === 'approve' || a.responsibility === 'review').map((a) => a.user_id);
  // Before anyone is assigned, only a gap in the project itself is worth raising.
  const noReviewer = assigned.length > 0 && !reviewers.some((id) => id !== req.owner_id);
  const uncovered = uncoveredFor(req.owner_id, roles, members);
  if (!noReviewer && uncovered.length === 0) return null;
  return {
    noReviewer,
    uncovered,
    addable: noReviewer
      ? members.filter((m) => m.user_id !== req.owner_id).flatMap((m) => {
        const role = roles.find((r) => m.project_roles.includes(r));
        return role ? [{ member: m, role }] : [];
      })
      : [],
    betterOwners: members.filter((m) => m.user_id !== req.owner_id && uncoveredFor(m.user_id, roles, members).length === 0
      && (assigned.length === 0 || reviewers.some((id) => id !== m.user_id))),
  };
}
