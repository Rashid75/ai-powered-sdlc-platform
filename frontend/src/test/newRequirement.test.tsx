import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { endpoints } from '../shared/api/endpoints';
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
    for (const name of ['Upload document', 'Import from Jira', 'Meeting notes']) {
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

  it('submits for AI analysis: creates, uploads attachments, then runs the analyst', async () => {
    vi.mocked(endpoints.projectPermissions).mockResolvedValue(['requirement.create', 'requirement.analyze']);
    vi.spyOn(endpoints, 'createRequirement').mockResolvedValue({ id: 'r-new' } as Requirement);
    const upload = vi.spyOn(endpoints, 'uploadDocument').mockResolvedValue({} as never);
    const run = vi.spyOn(endpoints, 'runAgent').mockResolvedValue({ id: 'run-1', status: 'queued' } as never);
    const poll = vi.spyOn(endpoints, 'agentRun')
      .mockResolvedValueOnce({ id: 'run-1', status: 'running' } as never)
      .mockResolvedValue({ id: 'run-1', status: 'succeeded' } as never);
    vi.spyOn(endpoints, 'requirement').mockResolvedValue({ id: 'r-new', project_id: 'p1', key: 'REQ-1', title: 'T', stage: 'ai_analysis', status: 'draft', current_version_label: '0.1', is_locked: false } as Requirement);
    vi.spyOn(endpoints, 'analysis').mockResolvedValue({
      run: null, profile: { type: 'Payment / payroll workflow', impact: null, impact_reason: null, systems: [], similar: [] },
      findings: [], questions: { drafts: 0, mandatory: 0, optional: 0, sections: [] },
    });
    const user = userEvent.setup();
    renderApp('/requirements/new?project=p1');
    await fill(user);

    const file = new File(['# BRD'], 'brd.md', { type: 'text/markdown' });
    await user.upload(screen.getByLabelText('Supporting files'), file);
    expect(screen.getByText('brd.md · attached')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Submit for AI analysis' }));
    expect(upload).toHaveBeenCalledWith('r-new', file);
    expect(run).toHaveBeenCalledWith('r-new', 'requirement_analyst');
    // It waits for the run to finish, then lands on the AI analysis screen (no workspace tabs).
    expect(await screen.findByText(/has not run on this requirement yet/, {}, { timeout: 4000 })).toBeInTheDocument();
    expect(poll).toHaveBeenCalledTimes(2);
    expect(screen.queryByRole('tab', { name: 'Documents' })).not.toBeInTheDocument();
  }, 30000);
});
