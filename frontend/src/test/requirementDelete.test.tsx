import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { endpoints } from '../shared/api/endpoints';
import type { Me, Requirement } from '../shared/api/types';
import { renderApp } from './renderApp';

vi.mock('../shared/api/system', () => ({
  getReady: () => Promise.resolve({ status: 'ok', checks: { database: 'ok' } }),
  getMeta: () =>
    Promise.resolve({ service: 'platform-api', version: '0.1.0', environment: 'local', api_version: 'v1' }),
}));

const ME: Me = {
  user: { id: 'u-pm', email: 'pm@example.test', display_name: 'Priya Manager', job_title: null, global_roles: [] },
  permissions: [], memberships: [], mfa_verified: false, auth_method: 'dev',
};

const REQ = {
  id: 'r1', project_id: 'p1', key: 'REQ-1', title: 'Payroll upload', stage: 'intake', status: 'draft',
  requirement_type: 'new_feature', priority: 'medium', current_version_label: '0.1', is_locked: false, completeness: 10,
} as Requirement;

beforeEach(() => {
  vi.restoreAllMocks();
  window.sessionStorage.setItem('ai-sdlc.dev-user', 'pm@example.test');
  vi.mocked(endpoints.authConfig).mockResolvedValue({ mode: 'local', dev_users: [] });
  vi.mocked(endpoints.me).mockResolvedValue(ME);
  vi.mocked(endpoints.projectPermissions).mockResolvedValue(['project.manage', 'requirement.edit']);
  vi.spyOn(endpoints, 'questions').mockResolvedValue([]);
  vi.spyOn(endpoints, 'notifications').mockResolvedValue({ items: [], total: 0, limit: 20, offset: 0, unread: 0 });
});

describe('Deleting a requirement', () => {
  it('asks for the key and a reason, then deletes', async () => {
    vi.spyOn(endpoints, 'requirement').mockResolvedValue(REQ);
    const del = vi.spyOn(endpoints, 'deleteRequirement').mockResolvedValue(null);
    const user = userEvent.setup();
    renderApp('/requirements/r1');

    await user.click(await screen.findByRole('button', { name: 'More' }));
    await user.click(await screen.findByRole('menuitem', { name: 'Delete requirement' }));
    const dialog = await screen.findByRole('dialog', { name: 'Delete REQ-1?' });
    const confirm = within(dialog).getByRole('button', { name: 'Delete requirement' });
    await user.type(within(dialog).getByLabelText('Reason'), 'Raised twice by mistake');
    expect(confirm).toBeDisabled();
    await user.type(within(dialog).getByLabelText('Requirement key to confirm'), 'req-1');
    await user.click(confirm);
    expect(del).toHaveBeenCalledWith('r1', 'REQ-1', 'Raised twice by mistake');
  });

  it('cannot delete an approved baseline, and others never see the option', async () => {
    vi.spyOn(endpoints, 'requirement').mockResolvedValue({ ...REQ, status: 'approved', is_locked: true });
    const user = userEvent.setup();
    renderApp('/requirements/r1');
    await user.click(await screen.findByRole('button', { name: 'More' }));
    expect(await screen.findByRole('menuitem', { name: 'Delete requirement' })).toHaveAttribute('aria-disabled', 'true');
  });

  it('is hidden without project management rights', async () => {
    vi.mocked(endpoints.projectPermissions).mockResolvedValue(['requirement.edit']);
    vi.spyOn(endpoints, 'requirement').mockResolvedValue(REQ);
    const user = userEvent.setup();
    renderApp('/requirements/r1');
    await user.click(await screen.findByRole('button', { name: 'More' }));
    await screen.findAllByRole('menuitem');
    expect(screen.queryByRole('menuitem', { name: 'Delete requirement' })).not.toBeInTheDocument();
  });
});
