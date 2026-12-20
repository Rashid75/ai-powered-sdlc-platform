import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { endpoints } from '../shared/api/endpoints';
import { ApiError } from '../shared/api/errors';
import type { Me, Project, Requirement, Template } from '../shared/api/types';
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

const PROJECT = { id: 'p1', key: 'CBP', name: 'Corporate Banking Portal' } as Project;

const TEMPLATE = {
  id: 't-pay', code: 'payment_workflow', version: 1, name: 'Payment / payroll workflow', description: null,
  requirement_type: 'payment_workflow', is_active: true,
  mandatory_sections: [
    { key: 'business_objective', title: 'Business objective' },
    { key: 'user_roles', title: 'User roles' },
  ],
  mandatory_stakeholder_roles: [], approval_roles: ['product_owner', 'security'], question_bank: [],
  min_quality_score: 85, ai_authority: {},
} as Template;

describe('New requirement page', () => {
  beforeEach(() => {
    window.sessionStorage.setItem('ai-sdlc.dev-user', 'ba@example.test');
    vi.mocked(endpoints.authConfig).mockResolvedValue({ mode: 'local', dev_users: [] });
    vi.mocked(endpoints.me).mockResolvedValue(ME);
    vi.spyOn(endpoints, 'projects').mockResolvedValue({ items: [PROJECT], total: 1, limit: 200, offset: 0 });
    vi.spyOn(endpoints, 'templates').mockResolvedValue([TEMPLATE]);
  });

  async function fill(user: ReturnType<typeof userEvent.setup>) {
    await user.click(await screen.findByRole('radio', { name: 'Form' }));
    await user.type(await screen.findByRole('textbox', { name: 'Title' }), 'Corporate beneficiary management');
    await user.click(screen.getByRole('combobox', { name: /template/i }));
    await user.click(await screen.findByRole('option', { name: 'Payment / payroll workflow' }));
    await user.type(screen.getByRole('textbox', { name: 'Business objective' }), 'Pay new suppliers online');
    await user.type(screen.getByRole('textbox', { name: 'Description' }), 'Users create and manage beneficiaries.');
  }

  it('is a page, not a dialog, with free text first and selected, and the form as the other option', async () => {
    vi.mocked(endpoints.projectPermissions).mockResolvedValue(['requirement.create']);
    renderApp('/requirements/new?project=p1');

    expect(await screen.findByRole('heading', { name: 'New requirement' })).toBeInTheDocument();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    const methods = screen.getByRole('radiogroup', { name: 'Intake method' });
    const radios = within(methods).getAllByRole('radio');
    expect(radios[0]).toHaveAccessibleName('Free text');
    expect(radios[0]).toHaveAttribute('aria-checked', 'true');
    expect(within(methods).getByRole('radio', { name: 'Form' })).toBeEnabled();
    for (const name of ['Import from a tool', 'Meeting notes']) {
      expect(within(methods).getByRole('radio', { name: `${name} (later phase)` })).toBeDisabled();
    }
  });

  it('free text: checks the description as you type, suggests the type and saves without a title', async () => {
    vi.mocked(endpoints.projectPermissions).mockResolvedValue(['requirement.create']);
    const create = vi.spyOn(endpoints, 'createRequirement').mockResolvedValue({ id: 'r-new' } as Requirement);
    vi.spyOn(endpoints, 'requirement').mockResolvedValue({ id: 'r-new', project_id: 'p1' } as Requirement);
    const user = userEvent.setup();
    renderApp('/requirements/new?project=p1');
    const box = await screen.findByRole('textbox', { name: 'Describe the requirement in your own words' });
    await user.type(box, 'Corporate users should be able to set up standing orders so supplier payments go out monthly.');

    expect(screen.getByText('3 of 4 found')).toBeInTheDocument();
    const check = screen.getByRole('list', { name: 'Description check' });
    expect(within(check).getAllByText('Found')).toHaveLength(3);
    expect(within(check).getByText('AI will ask')).toBeInTheDocument();
    // The type is suggested, not asked for.
    expect(screen.queryByRole('combobox', { name: 'Requirement type' })).not.toBeInTheDocument();
    expect(screen.getByLabelText('Suggested type')).toHaveTextContent('Looks like: Payment / payroll workflow');

    await user.click(screen.getByRole('button', { name: '+ Approval rules' }));
    expect(box).toHaveValue('Corporate users should be able to set up standing orders so supplier payments go out monthly.\nApproval rules: ');
    await user.type(box, 'a checker approves above SAR 50,000');
    expect(screen.getByText('4 of 4 found')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Save draft' }));
    expect(create).toHaveBeenCalledWith('p1', expect.objectContaining({
      title: 'Corporate users should be able to set up standing orders so supplier payments…',
      intake_channel: 'free_text', requirement_type: 'payment_workflow', template_id: 't-pay', priority: 'medium',
    }));
  }, 30000);

  it('updates the template checklist and saves a draft', async () => {
    vi.mocked(endpoints.projectPermissions).mockResolvedValue(['requirement.create']);
    const create = vi.spyOn(endpoints, 'createRequirement').mockResolvedValue({ id: 'r-new' } as Requirement);
    vi.spyOn(endpoints, 'requirement').mockResolvedValue({ id: 'r-new', project_id: 'p1' } as Requirement);
    const user = userEvent.setup();
    renderApp('/requirements/new?project=p1');
    await fill(user);

    const checklist = screen.getByText('Template checklist').closest('div') as HTMLElement;
    expect(within(checklist).getByText('Done')).toBeInTheDocument();
    expect(within(checklist).getByText('Missing')).toBeInTheDocument();
    // Without requirement.analyze there is no AI submit button.
    expect(screen.queryByRole('button', { name: 'Submit for AI analysis' })).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Save draft' }));
    expect(create).toHaveBeenCalledWith('p1', expect.objectContaining({
      title: 'Corporate beneficiary management', template_id: 't-pay', requirement_type: 'payment_workflow',
      intake_channel: 'form', business_objective: 'Pay new suppliers online',
    }));
   }, 15000);

  const REQ = {
    id: 'r-new', project_id: 'p1', key: 'REQ-1', title: 'T', stage: 'intake', status: 'draft',
    current_version_label: '0.1', is_locked: false,
  } as Requirement;
  const doc = (over: object) => ({
    id: 'd1', filename: 'brd.md', size_bytes: 10, status: 'extracted', page_count: null, error: null,
    pending: 2, accepted: 0, created_at: '2026-12-20T00:00:00Z', ...over,
  });
  const statement = (id: string, text: string) => ({
    id, seq: 1, text, page: null, section: 'Rules', suggested_type: 'business_rule', confidence: 0.9, status: 'pending',
  });
  function mockAnalysis() {
    vi.mocked(endpoints.projectPermissions).mockResolvedValue(['requirement.create', 'requirement.edit', 'requirement.analyze']);
    vi.spyOn(endpoints, 'createRequirement').mockResolvedValue({ id: 'r-new' } as Requirement);
    vi.spyOn(endpoints, 'requirement').mockResolvedValue(REQ);
    vi.spyOn(endpoints, 'questions').mockResolvedValue([]);
    vi.spyOn(endpoints, 'analysis').mockResolvedValue({
      run: null, profile: { type: 'Payment / payroll workflow', impact: null, impact_reason: null, systems: [], similar: [] },
      findings: [], questions: { drafts: 0, mandatory: 0, optional: 0, sections: [] },
    });
    return vi.spyOn(endpoints, 'runAgent').mockResolvedValue({ id: 'run-1', status: 'queued' } as never);
  }

  it('without a document: creates, runs the analyst and lands on its result', async () => {
    const run = mockAnalysis();
    vi.spyOn(endpoints, 'documents').mockResolvedValue([]);
    const poll = vi.spyOn(endpoints, 'agentRun')
      .mockResolvedValueOnce({ id: 'run-1', status: 'running' } as never)
      .mockResolvedValue({ id: 'run-1', status: 'succeeded' } as never);
    const user = userEvent.setup();
    renderApp('/requirements/new?project=p1');
    await fill(user);
    await user.click(screen.getByRole('button', { name: 'Submit for AI analysis' }));
    expect(run).toHaveBeenCalledWith('r-new', 'requirement_analyst');
    // It waits for the run to finish, then lands on the AI analysis screen (no workspace tabs).
    expect(await screen.findByText(/has not run on this requirement yet/, {}, { timeout: 4000 })).toBeInTheDocument();
    expect(poll).toHaveBeenCalledTimes(2);
    expect(screen.queryByRole('tab', { name: 'Documents' })).not.toBeInTheDocument();
  }, 30000);

  it('with a document (free text): reviews its statements first, then accepts the ticked ones and analyses', async () => {
    const run = mockAnalysis();
    const upload = vi.spyOn(endpoints, 'uploadDocument').mockResolvedValue(doc({}));
    vi.spyOn(endpoints, 'documents').mockResolvedValue([doc({})]);
    vi.spyOn(endpoints, 'statements').mockResolvedValue([statement('s1', 'Two people approve.'), statement('s2', 'The team met in March.')]);
    const accept = vi.spyOn(endpoints, 'acceptStatements').mockResolvedValue({ accepted: 1 });
    vi.spyOn(endpoints, 'agentRun').mockResolvedValue({ id: 'run-1', status: 'succeeded' } as never);
    const user = userEvent.setup();
    const { router } = renderApp('/requirements/new?project=p1');
    await user.type(await screen.findByRole('textbox', { name: 'Describe the requirement in your own words' }), 'Corporate users set up standing orders so supplier payments go out monthly.');
    const file = new File(['# BRD'], 'brd.md', { type: 'text/markdown' });
    await user.upload(screen.getByLabelText('Supporting files'), file);
    expect(screen.getByText('brd.md · attached')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Next: review document' }));

    expect(await screen.findByRole('heading', { name: 'Review your document' })).toBeInTheDocument();
    expect(upload).toHaveBeenCalledWith('r-new', file);
    expect(run).not.toHaveBeenCalled(); // nothing is analysed before the statements are chosen
    expect(await screen.findByText('2 of 2 selected')).toBeInTheDocument();
    await user.click(screen.getByRole('checkbox', { name: 'Use: The team met in March.' }));
    expect(screen.getByText('1 of 2 selected')).toBeInTheDocument();
    await user.click(await screen.findByRole('button', { name: 'Accept and run AI analysis' }));
    await waitFor(() => expect(router.state.location.search).toBe('?tab=analysis'));
    expect(accept).toHaveBeenCalledWith('d1', ['s1']);
    expect(run).toHaveBeenCalledWith('r-new', 'requirement_analyst');
  }, 30000);

  it('a document that could not be read says why and can be tried again', async () => {
    mockAnalysis();
    vi.spyOn(endpoints, 'documents')
      .mockResolvedValueOnce([doc({ status: 'failed', error: 'The AI provider could not be reached', pending: 0 })])
      .mockResolvedValue([doc({})]);
    vi.spyOn(endpoints, 'statements').mockResolvedValue([statement('s1', 'Two people approve.')]);
    const retry = vi.spyOn(endpoints, 'retryDocument').mockResolvedValue(doc({}));
    const user = userEvent.setup();
    renderApp('/requirements/r-new?tab=review');
    expect(await screen.findByText(/could not be reached/)).toBeInTheDocument();
    await user.click(await screen.findByRole('button', { name: 'Try again' }));
    expect(retry).toHaveBeenCalledWith('d1');
    expect(await screen.findByText('Two people approve.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Try again' })).not.toBeInTheDocument();
  }, 30000);

  it('a refused upload is reported, not hidden', async () => {
    mockAnalysis();
    vi.spyOn(endpoints, 'documents').mockResolvedValue([]);
    vi.spyOn(endpoints, 'uploadDocument').mockRejectedValue(new ApiError(422, 'validation_error', 'The PDF could not be read', null, null));
    const user = userEvent.setup();
    renderApp('/requirements/new?project=p1');
    await fill(user);
    await user.upload(screen.getByLabelText('Supporting files'), new File(['x'], 'bad.pdf', { type: 'application/pdf' }));
    await user.click(screen.getByRole('button', { name: 'Next: review document' }));
    expect(await screen.findByText('bad.pdf was not uploaded. The PDF could not be read')).toBeInTheDocument();
  }, 30000);

  it('warns on AI analysis when document statements are still waiting', async () => {
    mockAnalysis();
    vi.spyOn(endpoints, 'documents').mockResolvedValue([doc({})]);
    renderApp('/requirements/r-new?tab=analysis');
    expect(await screen.findByText(/2 document statements are not accepted yet/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Review them' })).toHaveAttribute('href', '/requirements/r-new?tab=review');
  });
});
