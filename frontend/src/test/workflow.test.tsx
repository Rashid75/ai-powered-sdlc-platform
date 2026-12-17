import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { endpoints } from '../shared/api/endpoints';
import type { Gate, Item, Me, Requirement, Review } from '../shared/api/types';
import { renderApp } from './renderApp';

vi.mock('../shared/api/system', () => ({
  getReady: () => Promise.resolve({ status: 'ok', checks: { database: 'ok' } }),
  getMeta: () =>
    Promise.resolve({ service: 'platform-api', version: '0.1.0', environment: 'local', api_version: 'v1' }),
}));

const ME: Me = {
  user: { id: 'u-po', email: 'po@example.test', display_name: 'Omar Owner', job_title: 'Product owner', global_roles: [] },
  permissions: ['requirement.approve'],
  memberships: [],
  mfa_verified: true,
  auth_method: 'dev',
};

const REQ: Requirement = {
  id: 'r1', project_id: 'p1', key: 'CBP-REQ-001', title: 'Bulk payroll upload', description: 'Upload payroll files.',
  business_objective: null, requirement_type: 'payment_workflow', template_id: 't1', stage: 'approval',
  status: 'in_review', priority: 'high', owner_id: 'u-ba', owner_name: 'Bilal Analyst',
  current_version_label: '0.2', is_locked: true, completeness: 100, updated_at: '2026-12-01T10:00:00Z',
};

const GATE: Gate = {
  ready: true,
  checks: [{ key: 'quality', label: 'Quality score at or above the template minimum', passed: true, detail: 'Score 92 (minimum 85)' }],
  approval_roles: ['product_owner', 'security'],
  signed_roles: [],
};

const REVIEW: Review = {
  id: 'rv1', version_label: '0.2', role: 'product_owner', reviewer_id: 'u-po', reviewer_name: 'Omar Owner',
  decision: 'pending', comment: null, mfa_verified: false, decided_at: null,
};

describe('Requirement workflow screens', () => {
  beforeEach(() => {
    vi.mocked(endpoints.authConfig).mockResolvedValue({
      mode: 'local',
      dev_users: [{ email: 'po@example.test', display_name: 'Omar Owner', job_title: 'Product owner', global_roles: [] }],
    });
    vi.mocked(endpoints.me).mockResolvedValue(ME);
  });

  it('asks for a demo user, then signs in through the switcher', async () => {
    vi.spyOn(endpoints, 'dashboard').mockResolvedValue({
      total: 1, by_stage: { approval: 1 }, by_status: { in_review: 1 }, awaiting_sign_off: 1, approved: 0,
      question_drafts_to_review: 0, average_completeness: 100, recent: [],
    });
    vi.spyOn(endpoints, 'tasks').mockResolvedValue({ total: 0, items: [] });
    const user = userEvent.setup();
    renderApp('/');

    expect(await screen.findByText(/choose a synthetic demo user/i)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Choose a demo user' }));
    await user.click(await screen.findByRole('menuitem', { name: /omar owner/i }));

    expect(await screen.findByText('Awaiting sign-off')).toBeInTheDocument();
    expect(window.sessionStorage.getItem('ai-sdlc.dev-user')).toBe('po@example.test');
  });

  it('shows the gate and lets the assigned reviewer approve', async () => {
    window.sessionStorage.setItem('ai-sdlc.dev-user', 'po@example.test');
    vi.spyOn(endpoints, 'requirement').mockResolvedValue(REQ);
    vi.spyOn(endpoints, 'gate').mockResolvedValue(GATE);
    vi.spyOn(endpoints, 'quality').mockResolvedValue([]);
    vi.spyOn(endpoints, 'reviews').mockResolvedValue([REVIEW]);
    const decide = vi.spyOn(endpoints, 'decide').mockResolvedValue({ ...REVIEW, decision: 'approved' });
    const user = userEvent.setup();
    // The old "approval" link still opens the Approve stage screen.
    renderApp('/requirements/r1?tab=approval');

    expect(await screen.findByText('Quality score at or above the template minimum')).toBeInTheDocument();
    expect(screen.getByText(/signing as/i)).toHaveTextContent('Signing as Product owner for v0.2');
    // A locked requirement under review cannot be resubmitted from the UI.
    expect(screen.queryByRole('button', { name: 'Request sign-off' })).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Approve' }));
    expect(decide).toHaveBeenCalledWith('r1', 'rv1', 'approved', undefined);
  });
  it('blocks confirming suggestions from an AI run you started', async () => {
    window.sessionStorage.setItem('ai-sdlc.dev-user', 'po@example.test');
    const item = (id: string, key: string, createdBy: string): Item => ({
      id, item_type: 'assumption', key, title: `Item ${key}`, body: {}, section: null,
      confirmation_state: 'ai_suggestion', origin: 'ai', parent_id: null, confidence: 0.8,
      confirmed_by_name: null, created_by: createdBy, sources: [],
    });
    vi.spyOn(endpoints, 'requirement').mockResolvedValue({ ...REQ, stage: 'consolidation', status: 'draft', is_locked: false });
    vi.spyOn(endpoints, 'items').mockResolvedValue([item('i1', 'ASM-001', 'u-po'), item('i2', 'ASM-002', 'u-ba')]);
    vi.mocked(endpoints.projectPermissions).mockResolvedValue(['requirement.confirm', 'requirement.edit']);
    const confirm = vi.spyOn(endpoints, 'confirmItems').mockResolvedValue([]);
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=items');

    expect(await screen.findByText('From your run: needs someone else')).toBeInTheDocument();
    const confirmButton = await screen.findByRole('button', { name: /confirm \(/i });
    await user.click(screen.getByRole('checkbox', { name: 'Select ASM-001' }));
    expect(screen.getByRole('status')).toHaveTextContent(/you started the ai run that suggested ASM-001/i);
    expect(confirmButton).toBeDisabled();

    await user.click(screen.getByRole('checkbox', { name: 'Select ASM-001' }));
    await user.click(screen.getByRole('checkbox', { name: 'Select ASM-002' }));
    expect(confirmButton).toBeEnabled();
    await user.click(confirmButton);
    expect(confirm).toHaveBeenCalledWith('r1', ['i2']);
  });

  it('lets a reviewer tick the role checklist, approve, or send a missing requirement back', async () => {
    window.sessionStorage.setItem('ai-sdlc.dev-user', 'po@example.test');
    vi.spyOn(endpoints, 'requirement').mockResolvedValue({ ...REQ, stage: 'validation', is_locked: false });
    vi.spyOn(endpoints, 'reviews').mockResolvedValue([{ ...REVIEW, kind: 'review' }]);
    vi.spyOn(endpoints, 'items').mockResolvedValue([]);
    vi.spyOn(endpoints, 'members').mockResolvedValue([
      { user_id: 'u-ba', display_name: 'Bilal Analyst', email: 'ba@example.test', job_title: null, project_roles: ['business_analyst'] },
    ]);
    vi.mocked(endpoints.projectPermissions).mockResolvedValue(['review.submit']);
    const decide = vi.spyOn(endpoints, 'decide').mockResolvedValue({ ...REVIEW, decision: 'approved' });
    const missing = vi.spyOn(endpoints, 'reportMissing').mockResolvedValue({ ...REVIEW, decision: 'changes_requested' });
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=validate');

    const approve = await screen.findByRole('button', { name: 'Approve from Product owner' });
    expect(approve).toBeDisabled();
    for (const box of screen.getAllByRole('checkbox')) await user.click(box);
    await user.click(approve);
    expect(decide).toHaveBeenCalledWith('r1', 'rv1', 'approved', undefined, [
      'Scope matches the business objective',
      'Priorities and out-of-scope items are right',
      'Stories describe real user value',
    ]);

    await user.click(await screen.findByRole('button', { name: 'Report missing requirement' }));
    await user.type(screen.getByRole('textbox', { name: 'What is missing' }), 'No cut-off rule');
    await user.type(screen.getByRole('textbox', { name: 'Suggested question' }), 'What happens after cut-off?');
    await user.click(screen.getByRole('combobox', { name: 'Ask' }));
    await user.click(await screen.findByRole('option', { name: /Bilal Analyst/ }));
    await user.click(screen.getByRole('button', { name: 'Send back' }));
    expect(missing).toHaveBeenCalledWith('r1', 'rv1', {
      issue_type: 'missing_requirement', what: 'No cut-off rule', question: 'What happens after cut-off?',
      owner_id: 'u-ba', due_date: undefined,
    });
  }, 20000);

  it('hands off an approved baseline without Jira', async () => {
    window.sessionStorage.setItem('ai-sdlc.dev-user', 'po@example.test');
    vi.spyOn(endpoints, 'requirement').mockResolvedValue({ ...REQ, status: 'approved', current_version_label: '1.0' });
    vi.spyOn(endpoints, 'items').mockResolvedValue([]);
    vi.spyOn(endpoints, 'decisions').mockResolvedValue([]);
    vi.spyOn(endpoints, 'traceability').mockResolvedValue([]);
    vi.spyOn(endpoints, 'handoffs').mockResolvedValue([]);
    vi.mocked(endpoints.projectPermissions).mockResolvedValue(['requirement.edit']);
    const handoff = vi.spyOn(endpoints, 'handoff').mockResolvedValue({});
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=handoff');

    expect(await screen.findByText(/Baseline v1.0 approved and locked/)).toBeInTheDocument();
    expect(screen.getByText('Jira sync')).toBeInTheDocument();
    expect(screen.getByText('Not connected yet; not required to hand off')).toBeInTheDocument();
    await user.click(screen.getByRole('radio', { name: 'No · straight to build' }));
    await user.click(screen.getByRole('button', { name: 'Hand off package' }));
    expect(handoff).toHaveBeenCalledWith('r1', 'Next step: Straight to build');
  });
});
