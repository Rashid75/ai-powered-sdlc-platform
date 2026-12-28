import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { reviewerProblem } from '../features/requirements/reviewerCheck';
import { endpoints } from '../shared/api/endpoints';
import type { Member, Requirement, StakeholderOverview } from '../shared/api/types';
import { renderApp } from './renderApp';

const member = (id: string, name: string, ...roles: string[]): Member =>
  ({ user_id: id, display_name: name, email: `${id}@example.test`, job_title: null, project_roles: roles });
const OMAR = member('po', 'Omar Owner', 'product_owner');
const BILAL = member('ba', 'Bilal Analyst', 'business_analyst');
const PRIYA = member('pm', 'Priya Manager', 'product_owner');

const view = (...people: [Member, string][]) => ({
  approval_roles: ['product_owner'],
  assignments: people.map(([m, responsibility]) => ({
    id: `a-${m.user_id}`, user_id: m.user_id, user_name: m.display_name, role: m.project_roles[0], status: 'assigned', responsibility,
  })),
}) as unknown as StakeholderOverview;
const TEAM = view([OMAR, 'approve'], [BILAL, 'input']);

describe('reviewerProblem', () => {
  it('finds an owner who is the only approver, and who could own it instead', () => {
    const p = reviewerProblem({ owner_id: 'po' }, TEAM, [OMAR, BILAL]);
    expect(p).toMatchObject({ noReviewer: true, uncovered: ['product_owner'], addable: [] });
    expect(p?.betterOwners.map((m) => m.user_id)).toEqual(['ba']);
  });

  it('offers another approver in the project who is not a stakeholder yet', () => {
    const p = reviewerProblem({ owner_id: 'po' }, TEAM, [OMAR, BILAL, PRIYA]);
    expect(p).toMatchObject({ noReviewer: true, uncovered: [] });
    expect(p?.addable.map((a) => a.member.user_id)).toEqual(['pm']);
  });

  it('is quiet when someone else can review and sign off, and before anyone is assigned', () => {
    expect(reviewerProblem({ owner_id: 'ba' }, TEAM, [OMAR, BILAL])).toBeNull();
    expect(reviewerProblem({ owner_id: 'ba' }, view(), [OMAR, BILAL])).toBeNull();
    expect(reviewerProblem({ owner_id: 'po' }, view(), [OMAR, BILAL])?.noReviewer).toBe(false);
  });
});

describe('Reviewer warning', () => {
  beforeEach(() => {
    window.sessionStorage.setItem('ai-sdlc.dev-user', 'po@example.test');
    vi.mocked(endpoints.me).mockResolvedValue({
      user: { id: 'po', email: 'po@example.test', display_name: 'Omar Owner', job_title: null, global_roles: [] },
      permissions: [], memberships: [], mfa_verified: false, auth_method: 'dev',
    });
    vi.mocked(endpoints.projectPermissions).mockResolvedValue(['requirement.edit', 'stakeholder.manage']);
    vi.spyOn(endpoints, 'requirement').mockResolvedValue({
      id: 'r1', project_id: 'p1', key: 'REQ-001', title: 'Reminders', stage: 'generation', status: 'draft', is_locked: false,
      owner_id: 'po', owner_name: 'Omar Owner', requirement_type: 'new_feature', priority: 'medium',
    } as unknown as Requirement);
    vi.spyOn(endpoints, 'items').mockResolvedValue([]);
    vi.spyOn(endpoints, 'quality').mockResolvedValue([]);
    vi.spyOn(endpoints, 'agentRuns').mockResolvedValue([]);
    vi.spyOn(endpoints, 'changeRequests').mockResolvedValue([]);
    vi.spyOn(endpoints, 'stakeholders').mockResolvedValue(TEAM);
  });

  it('blocks sending on Generate, says why, and lets the owner be changed', async () => {
    vi.spyOn(endpoints, 'members').mockResolvedValue([OMAR, BILAL]);
    const update = vi.spyOn(endpoints, 'updateRequirement').mockResolvedValue({} as never);
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=generate');

    expect(await screen.findByText('Nobody can review this requirement yet')).toBeInTheDocument();
    expect(await screen.findByRole('button', { name: 'Send for review' })).toBeDisabled();
    expect(screen.getByRole('link', { name: 'Open project members' })).toHaveAttribute('href', '/projects/p1?tab=members');
    await user.click(screen.getByRole('button', { name: 'Change owner' }));
    const dialog = within(await screen.findByRole('dialog', { name: 'Change the owner of REQ-001' }));
    expect(await dialog.findByText(/Bilal Analyst · Business analyst \(suggested\)/)).toBeInTheDocument();
    await user.click(dialog.getByRole('button', { name: 'Change owner' }));
    expect(update).toHaveBeenCalledWith('r1', { owner_id: 'ba' });
  });

  it('adds another approver as a stakeholder in one click', async () => {
    vi.spyOn(endpoints, 'members').mockResolvedValue([OMAR, BILAL, PRIYA]);
    const assign = vi.spyOn(endpoints, 'assign').mockResolvedValue({} as never);
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=stakeholders');

    await user.click(await screen.findByRole('button', { name: 'Add Priya Manager as Product owner' }));
    expect(assign).toHaveBeenCalledWith('r1', { user_id: 'pm', role: 'product_owner' });
  });
});
