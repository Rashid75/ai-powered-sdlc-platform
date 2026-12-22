import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { endpoints } from '../shared/api/endpoints';
import type { Me, Member, Project } from '../shared/api/types';
import { renderApp } from './renderApp';

vi.mock('../shared/api/system', () => ({
  getReady: () => Promise.resolve({ status: 'ok', checks: { database: 'ok' } }),
  getMeta: () =>
    Promise.resolve({ service: 'platform-api', version: '0.1.0', environment: 'local', api_version: 'v1' }),
}));

const OMAR: Me = {
  user: { id: 'u-po', email: 'po@example.test', display_name: 'Omar Owner', job_title: null, global_roles: [] },
  permissions: [], memberships: [], mfa_verified: false, auth_method: 'dev',
};

const PROJECT = {
  id: 'p1', key: 'TES', name: 'tst1', description: 'Synthetic test project', data_classification: 'internal',
  my_roles: ['project_manager'],
} as unknown as Project;

const MEMBERS: Member[] = [
  { user_id: 'u-po', display_name: 'Omar Owner', email: 'po@example.test', job_title: 'Product owner', project_roles: ['project_manager'] },
];

function signIn(permissions: string[]) {
  window.sessionStorage.setItem('ai-sdlc.dev-user', OMAR.user.email);
  vi.mocked(endpoints.authConfig).mockResolvedValue({ mode: 'local', dev_users: [] });
  vi.mocked(endpoints.me).mockResolvedValue(OMAR);
  vi.mocked(endpoints.projectPermissions).mockResolvedValue(permissions);
}

describe('Project members', () => {
  beforeEach(() => {
    vi.spyOn(endpoints, 'project').mockResolvedValue(PROJECT);
    vi.spyOn(endpoints, 'requirements').mockResolvedValue({ items: [], total: 0, limit: 100, offset: 0 } as never);
    vi.spyOn(endpoints, 'members').mockResolvedValue(MEMBERS);
  });

  it('lets a project manager add a business analyst', async () => {
    signIn(['project.view', 'project.manage']);
    vi.spyOn(endpoints, 'directory').mockResolvedValue({
      items: [
        { id: 'u-po', display_name: 'Omar Owner', email: 'po@example.test', job_title: 'Product owner' },
        { id: 'u-ba', display_name: 'Bilal Analyst', email: 'ba@example.test', job_title: 'Business analyst' },
      ],
      total: 2, limit: 200, offset: 0,
    });
    const save = vi.spyOn(endpoints, 'saveMember').mockResolvedValue(MEMBERS);
    const user = userEvent.setup();
    renderApp('/projects/p1?tab=members');

    const table = await screen.findByRole('table', { name: 'Members' });
    expect(within(table).getByText('Omar Owner')).toBeInTheDocument();
    expect(screen.getByText(/Nobody in this project is a Product owner, Business analyst/)).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: '+ Add member' }));
    await user.click(screen.getByRole('combobox', { name: 'Person' }));
    // People already in the project are not offered again.
    const options = (await screen.findAllByRole('option')).map((o) => o.textContent);
    expect(options).toEqual(['Bilal Analyst · Business analyst']);
    await user.click(screen.getByRole('option', { name: 'Bilal Analyst · Business analyst' }));
    expect(screen.getByRole('button', { name: 'Add' })).toBeDisabled();
    await user.click(screen.getByRole('checkbox', { name: 'Business analyst' }));
    await user.click(screen.getByRole('button', { name: 'Add' }));
    expect(save).toHaveBeenCalledWith('p1', 'u-ba', ['business_analyst']);
  });

  it('keeps later-phase roles when a manager edits someone', async () => {
    signIn(['project.view', 'project.manage']);
    vi.mocked(endpoints.members).mockResolvedValue([
      ...MEMBERS,
      { user_id: 'u-dev', display_name: 'Dana Developer', email: 'dev@example.test', job_title: null, project_roles: ['developer'] },
    ]);
    const save = vi.spyOn(endpoints, 'saveMember').mockResolvedValue(MEMBERS);
    const user = userEvent.setup();
    renderApp('/projects/p1?tab=members');
    const row = (await screen.findByText('Dana Developer')).closest('tr');
    if (!row) throw new Error('row missing');
    await user.click(within(row).getByRole('button', { name: 'Edit roles' }));
    await user.click(screen.getByRole('checkbox', { name: 'QA engineer' }));
    await user.click(screen.getByRole('button', { name: 'Save' }));
    expect(save).toHaveBeenCalledWith('p1', 'u-dev', ['qa_engineer', 'developer']);
  });

  it('shows members read-only without project.manage', async () => {
    signIn(['project.view']);
    renderApp('/projects/p1?tab=members');
    expect(await screen.findByRole('table', { name: 'Members' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '+ Add member' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Remove' })).not.toBeInTheDocument();
  });
});
