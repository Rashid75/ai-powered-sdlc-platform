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

  it('lists current-system documents, uploads one and reviews its statements', async () => {
    vi.mocked(endpoints.projectPermissions).mockResolvedValue(['requirement.edit']);
    const doc = {
      id: 'd1', filename: 'card-policy.xlsx', size_bytes: 4096, status: 'extracted', page_count: null, error: null,
      pending: 2, accepted: 1, rejected: 0, requirement_id: null, created_at: '2026-12-22T09:00:00Z',
    };
    vi.mocked(endpoints.projectDocuments).mockResolvedValue([doc]);
    const upload = vi.spyOn(endpoints, 'uploadProjectDocument').mockResolvedValue(doc);
    vi.spyOn(endpoints, 'statements').mockResolvedValue([
      { id: 's1', seq: 1, text: 'Card type: Corporate; Rule: A frozen card must reject every new payment.', page: null,
        section: 'Card limits, row 3', suggested_type: 'business_rule', confidence: 0.7, status: 'pending' },
      { id: 's2', seq: 2, text: 'Card type: Prepaid; Rule: Prepaid cards cannot be frozen.', page: null,
        section: 'Card limits, row 4', suggested_type: 'business_rule', confidence: 0.7, status: 'pending' },
    ]);
    const accept = vi.spyOn(endpoints, 'acceptStatements').mockResolvedValue({ accepted: 2 });
    // Let the test drop a file type the picker would hide, as drag and drop can.
    const user = userEvent.setup({ applyAccept: false });
    renderApp('/projects/p1?tab=current-system');

    const section = await screen.findByRole('region', { name: 'Current system' });
    expect(await within(section).findByText('card-policy.xlsx')).toBeInTheDocument();
    expect(within(section).getByText(/2 pending · 1 accepted · 0 rejected/)).toBeInTheDocument();
    // Deleting needs project.manage, which this user does not have.
    expect(within(section).queryByRole('button', { name: 'Delete card-policy.xlsx' })).not.toBeInTheDocument();

    // Several files at once in the upload dialog; the wrong type is flagged and never sent.
    await user.click(within(section).getByRole('button', { name: 'Add documents' }));
    const modal = await screen.findByRole('dialog', { name: 'Add current-system documents' });
    const pdf = new File(['x'], 'process.pdf', { type: 'application/pdf' });
    const sheet = new File(['y'], 'limits.xlsx');
    const exe = new File(['z'], 'tool.exe');
    await user.upload(within(modal).getByLabelText('Choose files to upload'), [pdf, sheet, exe]);
    const files = within(modal).getByRole('list', { name: 'Files to upload' });
    expect(within(files).getAllByRole('listitem')).toHaveLength(3);
    expect(within(files).getByText('This file type is not accepted.')).toBeInTheDocument();
    await user.click(within(files).getByRole('button', { name: 'Remove tool.exe' }));
    await user.click(within(modal).getByRole('button', { name: 'Upload 2 files' }));
    expect(await within(modal).findByText(/2 documents uploaded/)).toBeInTheDocument();
    expect(upload).toHaveBeenCalledTimes(2);
    expect(upload.mock.calls.map((c) => [c[0], c[1]])).toEqual([['p1', pdf], ['p1', sheet]]);
    await user.click(within(modal).getByRole('button', { name: 'Done' }));

    await user.click(await within(section).findByRole('button', { name: 'Review statements' }));
    const dialog = await screen.findByRole('dialog', { name: 'card-policy.xlsx' });
    await user.click(await within(dialog).findByRole('checkbox', { name: 'Select all pending statements' }));
    await user.click(within(dialog).getByRole('button', { name: 'Accept as current system (2)' }));
    expect(accept).toHaveBeenCalledWith('d1', ['s1', 's2']);
  });

  it('shows sections as tabs with counts and pages long requirement lists', async () => {
    const member = (id: string, name: string) => ({
      user_id: id, display_name: name, email: `${id}@example.test`, job_title: null, project_roles: ['business_analyst'],
    });
    vi.spyOn(endpoints, 'members').mockResolvedValue([member('u1', 'Bilal Analyst'), member('u2', 'Omar Owner')] as never);
    const user = userEvent.setup();
    renderApp('/projects/p1');

    const tabs = await screen.findByRole('tablist', { name: 'Project sections' });
    expect(within(tabs).getByRole('tab', { name: /Requirements/ })).toHaveAttribute('aria-selected', 'true');
    expect(await within(tabs).findByRole('tab', { name: 'Members 2' })).toBeInTheDocument();
    expect(within(tabs).getByRole('tab', { name: /^Current system \d+$/ })).toBeInTheDocument();
    // Rows are numbered, and the list is paged on the server.
    const table = await screen.findByRole('table', { name: 'Requirements' });
    expect(within(table).getAllByRole('row')[1]).toHaveTextContent(/^1/);
    expect(endpoints.requirements).toHaveBeenCalledWith('p1', expect.objectContaining({ limit: 10, offset: 0 }));
    expect(screen.getByText('1–2 of 2')).toBeInTheDocument();

    await user.click(within(tabs).getByRole('tab', { name: 'Members 2' }));
    const members = await screen.findByRole('table', { name: 'Members' });
    expect(within(members).getAllByRole('row')[2]).toHaveTextContent(/^2.*Omar Owner/);
    expect(screen.queryByRole('table', { name: 'Requirements' })).not.toBeInTheDocument();
    await user.type(screen.getByRole('textbox', { name: 'Search members' }), 'omar');
    expect(within(members).getAllByRole('row')).toHaveLength(2);
  });

  it('lets project managers restore a deleted requirement', async () => {
    vi.mocked(endpoints.projectPermissions).mockResolvedValue(['project.manage']);
    vi.mocked(endpoints.deletedRequirements).mockResolvedValue([{
      id: 'r9', key: 'REQ-9', title: 'Old payroll idea', status: 'draft', deleted_at: '2026-12-22T09:00:00Z',
      deleted_by_name: 'Priya Manager', delete_reason: 'Raised twice by mistake',
    }]);
    const restore = vi.spyOn(endpoints, 'restoreRequirement').mockResolvedValue({} as never);
    const user = userEvent.setup();
    renderApp('/projects/p1');
    await user.click(await screen.findByRole('button', { name: 'Show deleted requirements (1)' }));
    const table = await screen.findByRole('table', { name: 'Deleted requirements' });
    expect(within(table).getByText('Raised twice by mistake')).toBeInTheDocument();
    await user.click(within(table).getByRole('button', { name: 'Restore REQ-9' }));
    expect(restore).toHaveBeenCalledWith('r9');
  });

  it('offers a new requirement only to people who can create one', async () => {
    vi.mocked(endpoints.projectPermissions).mockResolvedValue(['requirement.create']);
    renderApp('/projects/p1');

    expect(await screen.findByRole('link', { name: 'New requirement' })).toHaveAttribute('href', '/requirements/new?project=p1');
  });
});
