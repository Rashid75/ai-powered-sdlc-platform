import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { endpoints } from '../shared/api/endpoints';
import type { Item, Me, Requirement } from '../shared/api/types';
import { renderApp } from './renderApp';

vi.mock('../shared/api/system', () => ({
  getReady: () => Promise.resolve({ status: 'ok', checks: { database: 'ok' } }),
  getMeta: () =>
    Promise.resolve({ service: 'platform-api', version: '0.1.0', environment: 'local', api_version: 'v1' }),
}));

const ME: Me = {
  user: { id: 'u-ba', email: 'ba@example.test', display_name: 'Bilal Analyst', job_title: null, global_roles: [] },
  permissions: [], memberships: [], mfa_verified: false, auth_method: 'dev',
};

const REQ = {
  id: 'r1', project_id: 'p1', key: 'REQ-1', title: 'Payroll upload', stage: 'generation', status: 'draft',
  requirement_type: 'new_feature', priority: 'medium', current_version_label: '0.1', is_locked: false, completeness: 40,
} as Requirement;

const item = (over: Partial<Item>): Item => ({
  id: 'i', item_type: 'business_rule', key: 'BR-01', title: 'Rule', body: {}, section: null, confirmation_state: 'draft',
  origin: 'manual', parent_id: null, confidence: null, confirmed_by_name: null, created_by: 'u-po', sources: [], ...over,
});

beforeEach(() => {
  vi.restoreAllMocks();
  window.sessionStorage.setItem('ai-sdlc.dev-user', 'ba@example.test');
  vi.mocked(endpoints.authConfig).mockResolvedValue({ mode: 'local', dev_users: [] });
  vi.mocked(endpoints.me).mockResolvedValue(ME);
  vi.mocked(endpoints.projectPermissions).mockResolvedValue(['requirement.edit', 'requirement.confirm']);
  vi.spyOn(endpoints, 'requirement').mockResolvedValue(REQ);
  vi.spyOn(endpoints, 'questions').mockResolvedValue([]);
  vi.spyOn(endpoints, 'notifications').mockResolvedValue({ items: [], total: 0, limit: 20, offset: 0, unread: 0 });
});

describe('All requirement items', () => {
  const ITEMS = [
    item({ id: 'a1', key: 'AC-001', item_type: 'acceptance_criterion', title: 'Second person approves', parent_id: 's1' }),
    item({ id: 'b1', key: 'BR-01', title: 'Limit is 50,000' }),
    item({ id: 'b2', key: 'BR-02', title: 'Old limit', confirmation_state: 'rejected', rejected_reason: 'Replaced by BR-01' }),
    item({ id: 's1', key: 'US-001', item_type: 'user_story', title: 'Upload payroll', confirmation_state: 'stakeholder_confirmed' }),
  ];

  it('groups items by type with criteria under their story, and filters by state', async () => {
    vi.spyOn(endpoints, 'items').mockResolvedValue(ITEMS);
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=items');
    const table = await screen.findByRole('table', { name: 'Requirement items' });
    const keys = () => within(screen.getByRole('table', { name: 'Requirement items' })).getAllByText(/^(US|AC|BR)-\d+$/).map((e) => e.textContent);
    expect(keys()).toEqual(['US-001', 'AC-001', 'BR-01', 'BR-02']);
    expect(within(table).getByText('Rejected: Replaced by BR-01')).toBeInTheDocument();

    await user.click(await screen.findByRole('checkbox', { name: 'Select BR-01' }));
    expect(screen.getByRole('button', { name: 'Confirm (1)' })).toBeEnabled();
    await user.click(screen.getByRole('button', { name: 'Needs confirmation (2)' }));
    // The story is filtered out, so its criterion stands in its own group; nothing stays selected.
    expect(keys()).toEqual(['AC-001', 'BR-01']);
    expect(screen.getByText('Acceptance criteria')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Confirm (0)' })).toBeDisabled();
  });

  it('rejects only after a reason is given', async () => {
    vi.spyOn(endpoints, 'items').mockResolvedValue(ITEMS);
    const reject = vi.spyOn(endpoints, 'rejectItems').mockResolvedValue(undefined as never);
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=items');
    await user.click(await screen.findByRole('checkbox', { name: 'Select BR-01' }));
    await user.click(screen.getByRole('button', { name: 'Reject' }));
    const dialog = await screen.findByRole('dialog', { name: 'Reject BR-01?' });
    expect(within(dialog).getByRole('button', { name: 'Reject' })).toBeDisabled();
    expect(reject).not.toHaveBeenCalled();
    await user.type(within(dialog).getByRole('textbox', { name: 'Reason' }), 'Out of scope');
    await user.click(within(dialog).getByRole('button', { name: 'Reject' }));
    expect(reject).toHaveBeenCalledWith('r1', ['b1'], 'Out of scope');
  });

  it('adds an item from the dialog', async () => {
    vi.spyOn(endpoints, 'items').mockResolvedValue(ITEMS);
    const create = vi.spyOn(endpoints, 'createItem').mockResolvedValue(item({}));
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=items');
    await user.click(await screen.findByRole('button', { name: '+ Add item' }));
    const dialog = await screen.findByRole('dialog', { name: 'Add an item' });
    await user.type(within(dialog).getByRole('textbox', { name: 'Title' }), 'Cut-off time');
    await user.type(within(dialog).getByRole('textbox', { name: 'Detail' }), 'Files after 16:00 go next day');
    await user.click(within(dialog).getByRole('button', { name: 'Add item' }));
    expect(create).toHaveBeenCalledWith('r1', {
      item_type: 'business_rule', title: 'Cut-off time', body: { detail: 'Files after 16:00 go next day' }, parent_id: null,
    });
  });

  it('offers no changes on a rejected requirement', async () => {
    vi.mocked(endpoints.requirement).mockResolvedValue({ ...REQ, status: 'rejected' });
    vi.spyOn(endpoints, 'transitions').mockResolvedValue([]);
    vi.spyOn(endpoints, 'items').mockResolvedValue(ITEMS);
    renderApp('/requirements/r1?tab=items');
    expect(await screen.findByText('Limit is 50,000')).toBeInTheDocument();
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^(Confirm \(|Reject$|Edit|\+ Add)/ })).not.toBeInTheDocument();
  });
});

describe('Source documents', () => {
  it('accepts the statements that still wait for a decision', async () => {
    vi.spyOn(endpoints, 'documents').mockResolvedValue([{
      id: 'd1', filename: 'brd.md', size_bytes: 2048, status: 'extracted', page_count: null, error: null,
      pending: 1, accepted: 1, created_at: '2026-12-19T00:00:00Z',
    }]);
    const statement = (id: string, seq: number, status: string) => ({
      id, seq, text: `Statement ${seq}`, page: 2, section: 'Rules', suggested_type: 'business_rule', confidence: 0.9, status,
    });
    vi.spyOn(endpoints, 'statements').mockResolvedValue([statement('s1', 1, 'accepted'), statement('s2', 2, 'pending')]);
    const accept = vi.spyOn(endpoints, 'acceptStatements').mockResolvedValue({ accepted: 1 });
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=documents');
    await user.click(await screen.findByRole('button', { name: 'Review statements' }));
    await user.click(await screen.findByRole('checkbox', { name: 'Select all waiting statements in brd.md' }));
    await user.click(screen.getByRole('button', { name: 'Accept as draft items (1)' }));
    expect(accept).toHaveBeenCalledWith('d1', ['s2']);
  });
});

describe('Overview', () => {
  it('shows the most urgent tasks first and every stage', async () => {
    vi.spyOn(endpoints, 'dashboard').mockResolvedValue({
      total: 3, by_stage: { ai_analysis: 3 }, by_status: {}, awaiting_sign_off: 0, approved: 0,
      question_drafts_to_review: 2, average_completeness: 20, recent: [],
    });
    const task = (title: string, due_date: string | null) => ({
      kind: 'review', title, requirement_id: 'r1', requirement_key: 'REQ-1', requirement_title: 'Payroll upload', link: '/requirements/r1', due_date,
    });
    vi.spyOn(endpoints, 'tasks').mockResolvedValue({ total: 2, items: [task('No date', null), task('Overdue one', '2020-01-01')] });
    renderApp('/');
    const list = await screen.findByRole('list', { name: 'Waiting for you' });
    expect(within(list).getAllByRole('link').map((l) => l.textContent)).toEqual([
      expect.stringContaining('Overdue one'), expect.stringContaining('No date'),
    ]);
    const stages = within(screen.getByRole('list', { name: 'Requirements by stage' })).getAllByRole('listitem');
    expect(stages).toHaveLength(9);
    expect(stages[1]).toHaveTextContent('3AI analysis');
  });
});
