import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { endpoints } from '../shared/api/endpoints';
import type { AnalysisView, Me, Requirement } from '../shared/api/types';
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
  id: 'r1', project_id: 'p1', key: 'REQ-014', title: 'Corporate beneficiary management', description: 'x',
  business_objective: null, requirement_type: 'payment_workflow', template_id: 't1', stage: 'ai_analysis',
  status: 'draft', priority: 'high', owner_id: 'u-po', owner_name: 'Ayesha Malik', current_version_label: '0.1',
  is_locked: false, completeness: 10, updated_at: '2026-12-16T00:00:00Z',
} as Requirement;

const finding = (id: string, kind: string, severity: string, title: string, question_key: string | null = null) => ({
  id, kind, severity, title, text: `${title} explained`, question_id: question_key ? `q-${id}` : null, question_key,
});

const VIEW: AnalysisView = {
  run: {
    id: 'run1', status: 'succeeded', summary: 'Corporate users need to manage beneficiaries. The submission does not yet define roles.',
    error: null, provider_kind: 'local_heuristic', model_id: 'heuristic-v1', prompt_version: 'analyst-v2',
    created_at: new Date().toISOString(), finished_at: new Date().toISOString(), sources: 3,
  },
  profile: {
    type: 'Payment / payroll workflow', impact: 'high', impact_reason: 'money movement',
    systems: ['Core banking API', 'Notifications'], similar: [{ id: 'r9', key: 'REQ-009', title: 'Payee check' }],
  },
  findings: [
    finding('f1', 'gap', 'high', 'User roles not defined', 'Q-01'),
    finding('f2', 'risk', 'high', 'Regulated money movement'),
    finding('f3', 'ambiguity', 'medium', "'Fast' is not measurable"),
    finding('f4', 'assumption', 'medium', 'No figures given'),
    finding('f5', 'scope_question', 'low', 'Channels are not stated'),
  ],
  questions: { drafts: 12, mandatory: 7, optional: 5, sections: ['User roles', 'Approval / maker-checker'] },
};

describe('AI analysis screen', () => {
  beforeEach(() => {
    window.sessionStorage.setItem('ai-sdlc.dev-user', 'ba@example.test');
    vi.mocked(endpoints.authConfig).mockResolvedValue({ mode: 'local', dev_users: [] });
    vi.mocked(endpoints.me).mockResolvedValue(ME);
    vi.spyOn(endpoints, 'requirement').mockResolvedValue(REQ);
  });

  it('shows findings against the existing system with their sources, and offers a re-run', async () => {
    vi.mocked(endpoints.projectPermissions).mockResolvedValue(['requirement.edit', 'requirement.analyze']);
    vi.spyOn(endpoints, 'analysis').mockResolvedValue({
      ...VIEW,
      findings: [
        ...VIEW.findings,
        {
          ...finding('f6', 'conflict', 'high', 'Contradicts the frozen card rule'),
          citations: [{ ref: 'REQ-003/BR-01', requirement_id: 'r3', requirement_key: 'REQ-003', title: 'Card policy', status: 'approved' }],
        },
        {
          ...finding('f7', 'duplicate', 'high', 'May duplicate REQ-011'),
          citations: [{ ref: 'REQ-011', requirement_id: 'r11', requirement_key: 'REQ-011', title: 'Beneficiaries', status: 'in_progress' }],
        },
        {
          ...finding('f9', 'impact', 'medium', 'Touches card-policy.xlsx'),
          citations: [{ ref: 'DOC/card-policy.xlsx#4', requirement_id: null, requirement_key: null, title: 'card-policy.xlsx', status: 'documentation', document_id: 'd1' }],
        },
        {
          ...finding('f10', 'impact', 'high', 'Existing rule MAX_TRANSFER_SAR'),
          citations: [{
            ref: 'acme/payments:src/payments/service.py#L2', requirement_id: null, requirement_key: null,
            title: 'acme/payments @ 1111111', status: 'code', repository_id: 'repo1', path: 'src/payments/service.py', line: 2,
            commit_sha: '1111111111111111111111111111111111111111',
          }],
        },
        finding('f8', 'decision', 'medium', 'Open decision in Q-02'),
      ],
      grounding: { requirements_checked: 12, documents_checked: 2, passages: 9, new_answers: 2, code_repositories: 1, code_passages: 4 },
    });
    const run = vi.spyOn(endpoints, 'runAgent').mockResolvedValue({} as never);
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=analysis');

    expect(await screen.findByText('Checked against 12 other requirements and 2 documents in this project (9 relevant passages). Also checked the code index of 1 repository (4 relevant entries).')).toBeInTheDocument();
    const groups = screen.getByRole('tablist', { name: 'Analysis findings' });
    await user.click(within(groups).getByRole('tab', { name: 'Existing system · 4' }));
    expect(screen.getByText('Conflict · high')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'REQ-003/BR-01 · Card policy · approved' })).toHaveAttribute('href', '/requirements/r3');
    expect(screen.getByRole('link', { name: 'REQ-011 · Beneficiaries · in progress' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'DOC/card-policy.xlsx#4 · card-policy.xlsx · current system' })).toHaveAttribute('href', '/projects/p1?tab=current-system');
    expect(screen.getByRole('link', { name: 'src/payments/service.py:2 · acme/payments @ 1111111 · code' })).toHaveAttribute('href', '/projects/p1?tab=current-system');
    await user.click(within(groups).getByRole('tab', { name: 'Decisions · 1' }));
    expect(screen.getByText('Open decision in Q-02')).toBeInTheDocument();

    expect(screen.getByText(/2 answers were confirmed since this analysis/)).toBeInTheDocument();
    const [rerun] = screen.getAllByRole('button', { name: 'Re-run analysis' });
    if (rerun) await user.click(rerun);
    expect(run).toHaveBeenCalledWith('r1', 'requirement_analyst');
  });

  it('shows the summary, four finding groups, profile and next step', async () => {
    vi.mocked(endpoints.projectPermissions).mockResolvedValue(['requirement.edit', 'stakeholder.manage']);
    vi.spyOn(endpoints, 'analysis').mockResolvedValue(VIEW);
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=analysis');

    expect(await screen.findByText(/does not yet define roles/)).toBeInTheDocument();
    expect(screen.getByText('Requirement Analyst · Local rules')).toBeInTheDocument();
    expect(screen.getByText(/on 3 sources/)).toBeInTheDocument();
    expect(screen.getByText('AI analysis complete')).toBeInTheDocument();
    // No nested workspace tabs on this screen; the stepper uses the mock's stage names.
    expect(screen.queryByRole('tab', { name: 'Documents' })).not.toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Elicitation' })).toBeInTheDocument();

    const groups = screen.getByRole('tablist', { name: 'Analysis findings' });
    expect(within(groups).getByRole('tab', { name: 'Gaps · 2' })).toHaveAttribute('aria-selected', 'true');
    for (const name of ['Ambiguities · 1', 'Assumptions · 1', 'Scope questions · 1']) {
      expect(within(groups).getByRole('tab', { name })).toBeInTheDocument();
    }
    expect(screen.getByText('User roles not defined')).toBeInTheDocument();
    expect(screen.getByText(/Question Q-01 drafted/)).toBeInTheDocument();
    // The gap that already has a question offers no second "Ask stakeholder".
    expect(screen.getAllByRole('button', { name: 'Ask stakeholder' })).toHaveLength(1);

    expect(screen.getByText('Core banking API, Notifications')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'REQ-009 Payee check' })).toBeInTheDocument();
    expect(screen.getByText('12')).toBeInTheDocument();
    expect(screen.getByText(/7 mandatory, 5 optional/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Next: assign stakeholders' })).toBeEnabled();

    await user.click(within(groups).getByRole('tab', { name: 'Ambiguities · 1' }));
    expect(screen.getByText("'Fast' is not measurable")).toBeInTheDocument();
  });

  it('moves on to Stakeholders once the requirement has advanced', async () => {
    vi.mocked(endpoints.projectPermissions).mockResolvedValue(['requirement.edit', 'stakeholder.manage']);
    vi.spyOn(endpoints, 'analysis').mockResolvedValue(VIEW);
    // The server moves the requirement; only a reload shows the workspace its new stage.
    vi.spyOn(endpoints, 'requirement')
      .mockResolvedValueOnce(REQ)
      .mockResolvedValue({ ...REQ, stage: 'stakeholders' });
    const move = vi.spyOn(endpoints, 'move').mockResolvedValue({ stage: 'stakeholders', status: 'draft' });
    const stakeholders = vi.spyOn(endpoints, 'stakeholders').mockReturnValue(new Promise(() => {}));
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=analysis');

    await user.click(await screen.findByRole('button', { name: 'Next: assign stakeholders' }));

    expect(move).toHaveBeenCalledWith('r1', 'stakeholders', 'AI analysis reviewed');
    await vi.waitFor(() => expect(stakeholders).toHaveBeenCalledWith('r1'));
    expect(screen.queryByText('Draft questions ready')).not.toBeInTheDocument();
  });

  it('asks a stakeholder about a finding and dismisses another', async () => {
    vi.mocked(endpoints.projectPermissions).mockResolvedValue(['requirement.edit', 'stakeholder.manage']);
    vi.spyOn(endpoints, 'analysis').mockResolvedValue(VIEW);
    const ask = vi.spyOn(endpoints, 'askAboutFinding').mockResolvedValue({} as never);
    const update = vi.spyOn(endpoints, 'updateFinding').mockResolvedValue({} as never);
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=analysis');

    await user.click(await screen.findByRole('button', { name: 'Ask stakeholder' }));
    expect(ask).toHaveBeenCalledWith('r1', 'f2');
    await user.click(screen.getAllByRole('button', { name: 'Dismiss' })[0] as HTMLElement);
    expect(update).toHaveBeenCalledWith('r1', 'f1', expect.objectContaining({ status: 'dismissed' }));
  });

  it('hides actions from people without the permissions', async () => {
    vi.mocked(endpoints.projectPermissions).mockResolvedValue([]);
    vi.spyOn(endpoints, 'analysis').mockResolvedValue(VIEW);
    renderApp('/requirements/r1?tab=analysis');
    expect(await screen.findByText('User roles not defined')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Dismiss' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Ask stakeholder' })).not.toBeInTheDocument();
  });

  it('shows progress while the analysis is still running', async () => {
    vi.mocked(endpoints.projectPermissions).mockResolvedValue([]);
    vi.spyOn(endpoints, 'analysis').mockResolvedValue({ ...VIEW, run: { ...(VIEW.run as NonNullable<AnalysisView['run']>), status: 'running', finished_at: null } });
    renderApp('/requirements/r1?tab=analysis');
    expect(await screen.findByRole('progressbar', { name: 'AI analysis running' })).toBeInTheDocument();
    expect(screen.queryByRole('tablist', { name: 'Analysis findings' })).not.toBeInTheDocument();
  });

  it('offers a retry when the analysis failed', async () => {
    vi.mocked(endpoints.projectPermissions).mockResolvedValue(['requirement.analyze']);
    const failed = {
      ...(VIEW.run as NonNullable<AnalysisView['run']>), status: 'failed', summary: null,
      error: 'The AI provider could not be reached', provider_kind: 'openai_compatible', model_id: 'gemini-2.5-flash',
    };
    vi.spyOn(endpoints, 'analysis').mockResolvedValue({ ...VIEW, run: failed, findings: [] });
    const run = vi.spyOn(endpoints, 'runAgent').mockResolvedValue({ id: 'run2', status: 'queued' } as never);
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=analysis');
    expect(await screen.findByText(/The analysis failed: The AI provider could not be reached/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Retry analysis' }));
    expect(run).toHaveBeenCalledWith('r1', 'requirement_analyst');
  });

  it('shows no retry to people who cannot run the analysis', async () => {
    vi.mocked(endpoints.projectPermissions).mockResolvedValue([]);
    vi.spyOn(endpoints, 'analysis').mockResolvedValue({
      ...VIEW, findings: [], run: { ...(VIEW.run as NonNullable<AnalysisView['run']>), status: 'failed', summary: null, error: 'Model error' },
    });
    renderApp('/requirements/r1?tab=analysis');
    expect(await screen.findByText(/The analysis failed: Model error/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Retry analysis' })).not.toBeInTheDocument();
  });
});
