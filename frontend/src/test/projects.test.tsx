import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { endpoints } from '../shared/api/endpoints';
import type { Project, Requirement } from '../shared/api/types';
import { renderApp } from './renderApp';

const PROJECT: Project = {
  id: 'p1', key: 'CBP', name: 'Corporate portal', description: 'Demo project', status: 'active',
  data_classification: 'internal', owner_name: 'Omar Owner', my_roles: ['business_analyst'], updated_at: '2026-12-01T10:00:00Z',
};
const requirement = (id: string, title: string, status: string, extra: Partial<Requirement> = {}): Requirement => ({
  id, project_id: 'p1', key: `REQ-${id}`, title, description: '', business_objective: null, requirement_type: 'new_feature',
  template_id: 't1', stage: 'discovery', status, priority: 'medium', owner_id: 'u1', owner_name: 'Bilal Analyst',
  current_version_label: '0.1', is_locked: false, completeness: 40, updated_at: '2026-12-01T10:00:00Z', ...extra,
});
const ALL = [
  requirement('002', 'Card limits', 'approved', { stage: 'handoff', is_locked: true, completeness: 100 }),
  requirement('001', 'Beneficiaries', 'draft'),
];

describe('Projects & requirements', () => {
  beforeEach(() => {
    window.sessionStorage.setItem('ai-sdlc.dev-user', 'ba@example.test');
    vi.mocked(endpoints.me).mockResolvedValue({
      user: { id: 'u1', email: 'ba@example.test', display_name: 'Bilal Analyst', job_title: null, global_roles: [] },
      permissions: [], memberships: [], mfa_verified: false, auth_method: 'dev',
    });
    vi.mocked(endpoints.projectPermissions).mockResolvedValue([]);
    vi.spyOn(endpoints, 'projects').mockResolvedValue({ items: [PROJECT], total: 1, limit: 200, offset: 0 });
    vi.spyOn(endpoints, 'project').mockResolvedValue(PROJECT);
    vi.spyOn(endpoints, 'members').mockResolvedValue([]);
    vi.spyOn(endpoints, 'requirements').mockImplementation((_, { q, status }) => {
      const found = ALL.filter((r) => !q || r.title.toLowerCase().includes((q as string).toLowerCase()));
      const items = found.filter((r) => !status || r.status === status);
      const status_counts: Record<string, number> = {};
      for (const r of found) status_counts[r.status] = (status_counts[r.status] ?? 0) + 1;
      return Promise.resolve({ items, total: items.length, limit: 100, offset: 0, status_counts });
    });
  });

  it('shows a card per project with its counts and opens the project', async () => {
    const user = userEvent.setup();
    const { router } = renderApp('/projects');

    const card = await screen.findByRole('link', { name: /Corporate portal/ });
    await waitFor(() => expect(within(card).getByText('Requirements').parentElement).toHaveTextContent('Requirements2'));
    expect(within(card).getByText('Approved').parentElement).toHaveTextContent('Approved1');
    expect(card).toHaveTextContent('Your role: Business analyst');
    expect(screen.queryByRole('button', { name: 'New project' })).not.toBeInTheDocument();
    await user.click(card);
    expect(router.state.location.pathname).toBe('/projects/p1');
  });

  it('lists requirements with stage and progress, and filters by status and text', async () => {
    const user = userEvent.setup();
    renderApp('/projects/p1');

    const table = await screen.findByRole('table', { name: 'Requirements' });
    expect(within(table).getByRole('link', { name: 'Beneficiaries' })).toHaveAttribute('href', '/requirements/001');
    expect(within(table).getByText('Step 4 of 9')).toBeInTheDocument();
    expect(within(table).getByTitle('Approved and locked')).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'New requirement' })).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Draft (1)' }));
    await waitFor(() => expect(screen.queryByRole('link', { name: 'Card limits' })).not.toBeInTheDocument());
    expect(screen.getByRole('link', { name: 'Beneficiaries' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'All (2)' })).toBeInTheDocument();

    await user.type(screen.getByRole('textbox', { name: 'Search requirements in this project' }), 'zzz');
    expect(await screen.findByText('No requirements match')).toBeInTheDocument();
  });

  it('offers a new requirement only to people who can create one', async () => {
    vi.mocked(endpoints.projectPermissions).mockResolvedValue(['requirement.create']);
    renderApp('/projects/p1');

    expect(await screen.findByRole('link', { name: 'New requirement' })).toHaveAttribute('href', '/requirements/new?project=p1');
  });
});
