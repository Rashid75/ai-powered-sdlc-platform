import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { endpoints } from '../shared/api/endpoints';
import type { AIChangeRequest, AIModel, AIProvider, AIRoute, Me } from '../shared/api/types';
import { renderApp } from './renderApp';

vi.mock('../shared/api/system', () => ({
  getReady: () => Promise.resolve({ status: 'ok', checks: { database: 'ok' } }),
  getMeta: () =>
    Promise.resolve({ service: 'platform-api', version: '0.1.0', environment: 'local', api_version: 'v1' }),
}));

const admin = (permissions: string[], mfa = true): Me => ({
  user: { id: 'u-admin', email: 'admin@example.test', display_name: 'Alex Admin', job_title: null, global_roles: ['administrator'] },
  permissions, memberships: [], mfa_verified: mfa, auth_method: 'dev',
});

const LOCAL: AIProvider = {
  id: 'p-local', name: 'Local heuristic (offline)', kind: 'local_heuristic', base_url: null, secret_ref: null,
  secret_configured: true, data_residency: 'In-platform', max_classification: 'restricted',
  classification_justification: null, inference_geo: null, is_enabled: true, notes: null, updated_at: '2026-12-17T08:00:00Z',
  target_host: null, allowed_hosts: [], host_allowed: true,
};
const GATEWAY: AIProvider = {
  ...LOCAL, id: 'p-gw', name: 'KSA gateway', kind: 'openai_compatible', base_url: 'https://gw.example.test/v1',
  secret_ref: 'AI_KSA_GATEWAY', secret_configured: false, data_residency: 'KSA (Riyadh)', max_classification: 'internal',
  target_host: 'gw.example.test', allowed_hosts: [], host_allowed: false,
};
const HEURISTIC: AIModel = {
  id: 'm-local', provider_id: 'p-local', model_id: 'heuristic-v1', display_name: 'Heuristic v1', effort: null,
  max_output_tokens: 16000, input_cost_per_mtok: '0', output_cost_per_mtok: '0', allow_refusal_fallback: false, is_enabled: true,
};
const GW_MODEL: AIModel = { ...HEURISTIC, id: 'm-gw', provider_id: 'p-gw', model_id: 'claude-opus-5-5', display_name: 'Claude Opus 5.5' };
const routesTo = (model: AIModel, provider: AIProvider): AIRoute[] =>
  ['requirement_analysis', 'answer_check', 'requirement_generation', 'quality_check', 'document_extraction'].map((task) => ({
    task, model_pk: model.id, model_name: model.display_name, provider_name: provider.name, provider_kind: provider.kind,
    max_classification: provider.max_classification, is_enabled: true,
  }));

const REQUEST: AIChangeRequest = {
  id: 'cr-1', action: 'enable_provider', target_id: 'p-gw', payload: {}, summary: 'Switch on KSA gateway', status: 'pending',
  created_by: 'u-other', requested_by_name: 'Noor Admin', created_at: '2026-12-17T09:00:00Z', decided_by: null,
  decided_by_name: null, decided_at: null, decision_note: null,
};

function signIn(permissions: string[], mfa = true) {
  window.sessionStorage.setItem('ai-sdlc.dev-user', 'admin@example.test');
  vi.mocked(endpoints.me).mockResolvedValue(admin(permissions, mfa));
}

describe('AI providers admin', () => {
  beforeEach(() => {
    vi.spyOn(endpoints, 'aiProviders').mockResolvedValue([LOCAL, GATEWAY]);
    vi.spyOn(endpoints, 'aiModels').mockResolvedValue([HEURISTIC]);
    vi.spyOn(endpoints, 'aiRoutes').mockResolvedValue(routesTo(HEURISTIC, LOCAL));
    vi.spyOn(endpoints, 'aiUsage').mockResolvedValue({ month_tokens: 0, monthly_token_limit: null, rows: [] });
    vi.spyOn(endpoints, 'aiChanges').mockResolvedValue([]);
  });

  it('says nothing leaves the platform and shows a missing API key', async () => {
    signIn(['ai.configure']);
    renderApp('/admin/ai');
    expect(await screen.findByText(/No external model is connected/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('tab', { name: 'Providers and models' }));
    const providers = await screen.findByRole('list', { name: 'Providers' });
    expect(within(providers).getByText('APP_SECRET_AI_KSA_GATEWAY missing')).toBeInTheDocument();
    // The server has not allowed the key to be sent to the gateway's host.
    expect(within(providers).getByText('gw.example.test not allowed')).toBeInTheDocument();
    expect(within(providers).getByText('Server allows: no hosts')).toBeInTheDocument();
    expect(within(providers).getByText('Not needed')).toBeInTheDocument();
  });

  it('adds an external provider switched off, with only a secret name, and needs an approval reference above Internal', async () => {
    signIn(['ai.configure']);
    const create = vi.spyOn(endpoints, 'createAiProvider').mockResolvedValue(GATEWAY);
    const user = userEvent.setup();
    renderApp('/admin/ai');
    await user.click(await screen.findByRole('tab', { name: 'Providers and models' }));
    await user.click(await screen.findByRole('button', { name: '+ Add provider' }));
    const dialog = screen.getByRole('dialog');
    await user.type(within(dialog).getByLabelText('Name'), 'KSA gateway');
    await user.type(within(dialog).getByLabelText('Gateway URL'), 'https://gw.example.test/v1');
    await user.type(within(dialog).getByLabelText('Secret name'), 'ksa-gateway');
    expect(within(dialog).getByRole('button', { name: 'Add' })).toBeDisabled(); // must start with AI_
    await user.clear(within(dialog).getByLabelText('Secret name'));
    await user.type(within(dialog).getByLabelText('Secret name'), 'ai-ksa-gateway');
    await user.type(within(dialog).getByLabelText('Where data is processed'), 'KSA (Riyadh)');
    // The key itself is never typed: there is no field for it.
    expect(within(dialog).queryByLabelText(/api key/i)).not.toBeInTheDocument();
    await user.click(within(dialog).getByRole('combobox', { name: 'Highest data level it may receive' }));
    await user.click(await screen.findByRole('option', { name: 'Confidential' }));
    expect(within(dialog).getByRole('button', { name: 'Add' })).toBeDisabled();
    await user.type(within(dialog).getByLabelText(/Approval reference/), 'DPIA-2026-014');
    await user.click(within(dialog).getByRole('button', { name: 'Add' }));
    expect(create).toHaveBeenCalledWith(expect.objectContaining({
      name: 'KSA gateway', kind: 'openai_compatible', secret_ref: 'AI_KSA_GATEWAY', max_classification: 'confidential',
      classification_justification: 'DPIA-2026-014', is_enabled: false,
    }));
  }, 20000);

  it('sends routing to an external model for approval and warns once content leaves the platform', async () => {
    signIn(['ai.configure']);
    vi.mocked(endpoints.aiProviders).mockResolvedValue([LOCAL, { ...GATEWAY, is_enabled: true, secret_configured: true }]);
    vi.mocked(endpoints.aiModels).mockResolvedValue([HEURISTIC, GW_MODEL]);
    const route = vi.spyOn(endpoints, 'setAiRoute').mockResolvedValue({
      ...REQUEST, action: 'route_task', created_by: 'u-admin', summary: "Send 'requirement analysis' to KSA gateway",
    });
    const user = userEvent.setup();
    renderApp('/admin/ai');
    await user.click(await screen.findByRole('combobox', { name: /Model for AI analysis/ }));
    await user.click(await screen.findByRole('option', { name: 'KSA gateway · Claude Opus 5.5' }));
    expect(route).toHaveBeenCalledWith('requirement_analysis', 'm-gw');
    expect(await screen.findByText(/Sent for approval: Send 'requirement analysis' to KSA gateway/)).toBeInTheDocument();

    vi.mocked(endpoints.aiRoutes).mockResolvedValue(routesTo(GW_MODEL, GATEWAY).slice(0, 1).concat(routesTo(HEURISTIC, LOCAL).slice(1)));
    renderApp('/admin/ai');
    expect(await screen.findByText(/1 task sends requirement content to an external model/)).toBeInTheDocument();
  });

  it('lets a second administrator approve, and never one’s own request', async () => {
    signIn(['ai.configure']);
    vi.mocked(endpoints.aiChanges).mockResolvedValue([
      REQUEST,
      { ...REQUEST, id: 'cr-2', created_by: 'u-admin', requested_by_name: 'Alex Admin', summary: 'Send quality check to KSA gateway' },
    ]);
    const approve = vi.spyOn(endpoints, 'approveAiChange').mockResolvedValue({ ...REQUEST, status: 'approved' });
    const user = userEvent.setup();
    renderApp('/admin/ai');
    const table = await screen.findByRole('table', { name: 'Pending approvals' });
    const rows = within(table).getAllByRole('row').slice(1);
    expect(within(rows[1] as HTMLElement).queryByRole('button', { name: 'Approve' })).not.toBeInTheDocument();
    expect(within(rows[1] as HTMLElement).getByText('Waiting for another administrator')).toBeInTheDocument();
    await user.click(within(rows[0] as HTMLElement).getByRole('button', { name: 'Approve' }));
    expect(approve).toHaveBeenCalledWith('cr-1');
  });

  it('asks for MFA before anything can be changed or approved', async () => {
    signIn(['ai.configure'], false);
    vi.mocked(endpoints.aiChanges).mockResolvedValue([REQUEST]);
    renderApp('/admin/ai');
    expect(await screen.findByText(/signed in without multi-factor authentication/)).toBeInTheDocument();
    expect(await screen.findByRole('button', { name: 'Approve' })).toBeDisabled();
  });

  it('opens the tab in the link: usage totals and past decisions', async () => {
    signIn(['ai.configure']);
    vi.mocked(endpoints.aiUsage).mockResolvedValue({
      month_tokens: 1500, monthly_token_limit: 2000,
      rows: [
        { task: 'quality_check', provider_kind: 'openai_compatible', model_id: 'small', calls: 2, input_tokens: 100, output_tokens: 50, cost_usd: '0.25', blocked_or_failed: 1 },
        { task: 'answer_check', provider_kind: 'openai_compatible', model_id: 'large', calls: 3, input_tokens: 1000, output_tokens: 350, cost_usd: '1.50', blocked_or_failed: 0 },
      ],
    });
    vi.mocked(endpoints.aiChanges).mockResolvedValue([
      { ...REQUEST, status: 'rejected', decided_by_name: 'Alex Admin', decision_note: 'No DPIA yet' },
    ]);
    const user = userEvent.setup();
    renderApp('/admin/ai?tab=usage');
    expect(await screen.findByText('1,500 of 2,000 tokens allowed this month')).toBeInTheDocument();
    expect(screen.getByRole('progressbar', { name: 'Monthly limit used' })).toHaveAttribute('aria-valuenow', '75');
    expect(screen.getByText('$1.75')).toBeInTheDocument();
    // The heaviest use comes first.
    expect(within(screen.getByRole('table', { name: 'AI usage' })).getAllByRole('row')[1]).toHaveTextContent('Answer check');

    // Nothing is pending, so the approval card is not shown; the decision is in the history.
    expect(screen.queryByText('Changes waiting for a second administrator')).not.toBeInTheDocument();
    await user.click(screen.getByRole('tab', { name: 'Approval history' }));
    expect(screen.getByRole('table', { name: 'Approval history' })).toHaveTextContent('Reason: No DPIA yet');
  });

  it('is not shown to people without ai.configure', async () => {
    signIn([]);
    renderApp('/admin/ai');
    expect(await screen.findByText('AI providers are managed by a platform administrator.')).toBeInTheDocument();
  });

  it('deletes an unrouted provider after confirmation and blocks routed or built-in ones', async () => {
    signIn(['ai.configure']);
    vi.mocked(endpoints.aiModels).mockResolvedValue([HEURISTIC, GW_MODEL]);
    const delProvider = vi.spyOn(endpoints, 'deleteAiProvider').mockResolvedValue();
    const user = userEvent.setup();
    renderApp('/admin/ai');

    await user.click(await screen.findByRole('tab', { name: 'Providers and models' }));
    const providers = await screen.findByRole('list', { name: 'Providers' });
    // The local engine is the fallback for every task; its model handles all tasks here.
    expect(within(providers).getByRole('button', { name: 'Delete Local heuristic (offline)' })).toBeDisabled();
    const models = screen.getByRole('table', { name: 'Models' });
    expect(within(models).getByRole('button', { name: 'Delete Heuristic v1' })).toBeDisabled();
    expect(within(models).getByRole('button', { name: 'Delete Claude Opus 5.5' })).toBeEnabled();

    await user.click(within(providers).getByRole('button', { name: 'Delete KSA gateway' }));
    const dialog = await screen.findByRole('dialog', { name: 'Delete KSA gateway?' });
    expect(within(dialog).getByText(/Claude Opus 5.5/)).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: 'Delete' }));
    expect(delProvider).toHaveBeenCalledWith('p-gw');
  });
});
