import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AxiosError } from 'axios';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { createApiClient } from '../shared/api/client';
import { endpoints } from '../shared/api/endpoints';
import type { Me, Project, Requirement, Version } from '../shared/api/types';
import { renderApp } from './renderApp';

const ME: Me = {
  user: { id: 'u-ba', email: 'ba@example.test', display_name: 'Bilal Analyst', job_title: null, global_roles: [] },
  permissions: [], memberships: [], mfa_verified: false, auth_method: 'dev',
};
const requirement = (n: number, title: string, extra: Partial<Requirement> = {}): Requirement => ({
  id: `r${n}`, project_id: 'p1', key: `REQ-00${n}`, title, description: '', business_objective: null, requirement_type: 'new_feature',
  template_id: 't1', stage: 'discovery', status: 'draft', priority: 'medium', owner_id: 'u-ba', owner_name: 'Bilal Analyst',
  current_version_label: '0.1', baseline_version_id: null, is_locked: false, completeness: 40, updated_at: '2026-12-01T10:00:00Z', ...extra,
});
const CHANGING = requirement(1, 'Payroll upload', { current_version_label: '1.1', baseline_version_id: 'v10', stage: 'generation' });
const LIST = [
  CHANGING, requirement(2, 'Card limits'), requirement(3, 'Statements', { status: 'approved', is_locked: true, baseline_version_id: 'v1', stage: 'handoff' }),
];
const version = (label: string, status: string, approved: string | null): Version => ({
  id: `v${label}`, label, status, content_hash: 'abc', change_reason: null, approved_at: approved, created_at: '2026-12-01T10:00:00Z',
});

let saved: string[] = [];

beforeEach(() => {
  vi.restoreAllMocks();
  saved = [];
  window.sessionStorage.setItem('ai-sdlc.dev-user', 'ba@example.test');
  vi.mocked(endpoints.authConfig).mockResolvedValue({ mode: 'local', dev_users: [] });
  vi.mocked(endpoints.me).mockResolvedValue(ME);
  vi.mocked(endpoints.projectPermissions).mockResolvedValue([]);
  vi.spyOn(endpoints, 'project').mockResolvedValue({
    id: 'p1', key: 'CBP', name: 'Corporate portal', description: '', status: 'active', data_classification: 'internal',
    owner_name: null, my_roles: [], updated_at: '2026-12-01T10:00:00Z',
  } as Project);
  vi.spyOn(endpoints, 'members').mockResolvedValue([]);
  vi.spyOn(endpoints, 'projectDocuments').mockResolvedValue([]);
  vi.spyOn(endpoints, 'questions').mockResolvedValue([]);
  vi.spyOn(endpoints, 'items').mockResolvedValue([]);
  vi.spyOn(endpoints, 'notifications').mockResolvedValue({ items: [], total: 0, limit: 20, offset: 0, unread: 0 });
  vi.spyOn(endpoints, 'requirement').mockResolvedValue(CHANGING);
  vi.spyOn(endpoints, 'requirements').mockResolvedValue({ items: LIST, total: 3, limit: 200, offset: 0, status_counts: { draft: 2, approved: 1 } });
  vi.spyOn(endpoints, 'versions').mockResolvedValue([
    version('1.1', 'draft', null), version('1.0', 'approved', '2026-12-02T10:00:00Z'),
  ]);
  vi.spyOn(endpoints, 'exportRequirements').mockResolvedValue({ blob: new Blob(['x']), filename: 'CBP-REQ-001-v1.0-baseline.pdf' });
  URL.createObjectURL = vi.fn(() => 'blob:x');
  URL.revokeObjectURL = vi.fn();
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function click(this: HTMLAnchorElement) { saved.push(this.download); });
});

describe('Export dialog', () => {
  it('exports one requirement in the chosen version, format and sections', async () => {
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=items');
    await user.click(await screen.findByRole('button', { name: 'Export' }));
    const dialog = await screen.findByRole('dialog', { name: 'Export REQ-001' });

    await user.click(within(dialog).getByRole('combobox', { name: 'Version' }));
    await user.click(await screen.findByRole('option', { name: 'v1.0, approved baseline' }));
    await user.click(within(dialog).getByRole('combobox', { name: 'Format' }));
    await user.click(await screen.findByRole('option', { name: /^PDF/ }));
    await user.click(within(dialog).getByRole('checkbox', { name: 'Decisions' }));
    expect(within(dialog).getByRole('checkbox', { name: /AI suggestions/ })).not.toBeChecked();
    await user.click(within(dialog).getByRole('button', { name: 'Export' }));

    await waitFor(() => expect(saved).toEqual(['CBP-REQ-001-v1.0-baseline.pdf']));
    expect(endpoints.exportRequirements).toHaveBeenCalledWith('p1', {
      format: 'pdf', requirement_ids: ['r1'], version: '1.0', include_ai_suggestions: false,
      sections: ['answers', 'approvals', 'quality', 'changes'],
    });
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  });

  it('exports the project: everything, what a filter shows, or approved baselines', async () => {
    const user = userEvent.setup();
    renderApp('/projects/p1');
    await user.click(await screen.findByRole('button', { name: 'Export' }));
    const dialog = await screen.findByRole('dialog', { name: 'Export requirements' });
    expect(await within(dialog).findByRole('button', { name: 'Export 3' })).toBeEnabled();

    await user.click(within(dialog).getByRole('checkbox', { name: /REQ-002/ }));
    expect(within(dialog).getByRole('button', { name: 'Export 2' })).toBeEnabled();
    await user.click(within(dialog).getByRole('combobox', { name: 'Status' }));
    await user.click(await screen.findByRole('option', { name: 'Approved' }));
    expect(within(dialog).getByRole('button', { name: 'Export 1' })).toBeEnabled();

    await user.click(within(dialog).getByRole('radio', { name: 'Approved baselines only' }));
    expect(within(dialog).queryByRole('checkbox', { name: /REQ-002/ })).not.toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: 'Export 2' }));
    await waitFor(() => expect(endpoints.exportRequirements).toHaveBeenCalledWith('p1', expect.objectContaining({
      format: 'docx', requirement_ids: ['r1', 'r3'], version: 'baseline',
    })));
  });
});

it('reads the message of a failed download', async () => {
  const client = createApiClient('http://api.test');
  client.defaults.adapter = (config) => {
    const body = new Blob([JSON.stringify({ error: { code: 'not_found', message: 'REQ-001 does not have an approved baseline', details: null, request_id: null } })]);
    return Promise.reject(new AxiosError('failed', '404', config, null, {
      status: 404, statusText: '', headers: {}, config, data: body,
    }));
  };
  await expect(client.post('/exports')).rejects.toMatchObject({ status: 404, message: 'REQ-001 does not have an approved baseline' });
});
