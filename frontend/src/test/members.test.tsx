import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { endpoints } from '../shared/api/endpoints';
import { ApiError } from '../shared/api/errors';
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

  const DIRECTORY = {
    items: [
      { id: 'u-po', display_name: 'Omar Owner', email: 'po@example.test', job_title: 'Product owner' },
      { id: 'u-ba', display_name: 'Bilal Analyst', email: 'ba@example.test', job_title: 'Business analyst' },
      { id: 'u-qa', display_name: 'Quinn Tester', email: 'qa@example.test', job_title: 'QA engineer' },
      { id: 'u-x', display_name: 'Uma Other', email: 'uma@example.test', job_title: null },
    ],
    total: 4, limit: 200, offset: 0,
  };

  async function openAdd() {
    signIn(['project.view', 'project.manage']);
    vi.spyOn(endpoints, 'directory').mockResolvedValue(DIRECTORY);
    const user = userEvent.setup();
    renderApp('/projects/p1?tab=members');
    await user.click(await screen.findByRole('button', { name: '+ Add members' }));
    const dialog = await screen.findByRole('dialog', { name: 'Add members' });
    await within(dialog).findByRole('checkbox', { name: 'Add Bilal Analyst' });
    return { user, dialog };
  }

  it('warns that one product owner cannot sign off what they own, until a second is picked', async () => {
    vi.mocked(endpoints.templates).mockResolvedValue([{ approval_roles: ['product_owner'] }, { approval_roles: ['security', 'product_owner'] }] as never);
    vi.mocked(endpoints.members).mockResolvedValue([{ ...MEMBERS[0], project_roles: ['product_owner'] } as Member]);
    const { user, dialog } = await openAdd();
    const d = within(dialog);
    expect(d.getByText('Omar Owner is the only Product owner.')).toBeInTheDocument();
    await user.click(d.getByRole('checkbox', { name: 'Add Uma Other' }));
    await user.click(within(d.getByRole('group', { name: 'Roles for Uma Other' })).getByRole('checkbox', { name: 'Product owner' }));
    expect(d.queryByText('Omar Owner is the only Product owner.')).not.toBeInTheDocument();
  });

  it('adds several people at once, each with the role their job title suggests', async () => {
    const add = vi.spyOn(endpoints, 'addMembers').mockResolvedValue(MEMBERS);
    const { user, dialog } = await openAdd();
    const d = within(dialog);
    // People already in the project are not offered again.
    expect(d.queryByText('Omar Owner')).not.toBeInTheDocument();
    expect(d.getByRole('button', { name: 'Add member' })).toBeDisabled();
    expect(d.getByText(/^Roles nobody has yet: Product owner, Business analyst/)).toBeInTheDocument();

    await user.click(d.getByRole('checkbox', { name: 'Add Bilal Analyst' }));
    await user.click(d.getByRole('checkbox', { name: 'Add Quinn Tester' }));
    const quinn = within(d.getByRole('group', { name: 'Roles for Quinn Tester' }));
    expect(quinn.getByRole('checkbox', { name: 'QA engineer' })).toBeChecked();
    await user.click(quinn.getByRole('checkbox', { name: 'Security' }));
    expect(d.getByText('2 selected')).toBeInTheDocument();
    await user.click(d.getByRole('button', { name: 'Add 2 members' }));
    expect(add).toHaveBeenCalledWith('p1', [
      { user_id: 'u-ba', project_roles: ['business_analyst'] },
      { user_id: 'u-qa', project_roles: ['qa_engineer', 'security'] },
    ]);
    expect(await screen.findByText('Added Bilal Analyst, Quinn Tester.')).toBeInTheDocument();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('needs a role for everyone, finds people by email and keeps ticked people in view', async () => {
    const { user, dialog } = await openAdd();
    const d = within(dialog);
    await user.click(d.getByRole('checkbox', { name: 'Add Uma Other' }));
    expect(d.getByText('Choose at least one role.')).toBeInTheDocument();
    expect(d.getByRole('button', { name: 'Add member' })).toBeDisabled();
    await user.click(within(d.getByRole('group', { name: 'Roles for Uma Other' })).getByRole('checkbox', { name: 'Security' }));
    expect(d.getByRole('button', { name: 'Add member' })).toBeEnabled();
    await user.type(d.getByRole('textbox', { name: 'Search people' }), 'qa@example');
    expect(d.getByText('Quinn Tester')).toBeInTheDocument();
    expect(d.getByText('Uma Other')).toBeInTheDocument();
    expect(d.queryByText('Bilal Analyst')).not.toBeInTheDocument();
  });

  it('keeps the choices and shows the reason when adding fails', async () => {
    vi.spyOn(endpoints, 'addMembers').mockRejectedValue(new ApiError(409, 'conflict', 'Already in this project: Bilal Analyst', null, null));
    const { user, dialog } = await openAdd();
    await user.click(within(dialog).getByRole('checkbox', { name: 'Add Bilal Analyst' }));
    await user.click(within(dialog).getByRole('button', { name: 'Add member' }));
    expect(await within(dialog).findByText(/Already in this project: Bilal Analyst/)).toBeInTheDocument();
    expect(within(dialog).getByRole('checkbox', { name: 'Add Bilal Analyst' })).toBeChecked();
  });

  it('asks before removing someone', async () => {
    signIn(['project.view', 'project.manage']);
    const remove = vi.spyOn(endpoints, 'removeMember').mockResolvedValue([]);
    const user = userEvent.setup();
    renderApp('/projects/p1?tab=members');
    await user.click(await screen.findByRole('button', { name: 'Remove' }));
    expect(remove).not.toHaveBeenCalled();
    const dialog = await screen.findByRole('dialog', { name: 'Remove Omar Owner?' });
    await user.click(within(dialog).getByRole('button', { name: 'Remove' }));
    expect(remove).toHaveBeenCalledWith('p1', 'u-po');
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
    expect(screen.queryByRole('button', { name: '+ Add members' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Remove' })).not.toBeInTheDocument();
  });
});
