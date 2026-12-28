import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { endpoints } from '../shared/api/endpoints';
import { ApiError } from '../shared/api/errors';
import type { AIChangeRequest, AIModel, AIProvider, AITask, AIUsageRow, Me } from '../shared/api/types';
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

const GEMINI: AIProvider = {
  id: 'p-gem', name: 'Gemini', kind: 'gemini', base_url: null, secret_ref: 'AI_GEMINI', secret_configured: true,
  data_residency: 'Provider-hosted', max_classification: 'confidential', classification_justification: 'DPIA-1', inference_geo: null,
  is_enabled: true, notes: null, updated_at: '2026-12-17T08:00:00Z', target_host: 'generativelanguage.googleapis.com',
  allowed_hosts: ['generativelanguage.googleapis.com'], host_allowed: true, tested_at: null, test_ok: null, test_message: null,
};
const GATEWAY: AIProvider = {
  ...GEMINI, id: 'p-gw', name: 'KSA gateway', kind: 'openai_compatible', base_url: 'https://gw.example.test/v1',
  secret_ref: 'AI_KSA_GATEWAY', secret_configured: false, data_residency: 'KSA (Riyadh)', max_classification: 'internal',
  target_host: 'gw.example.test', allowed_hosts: [], host_allowed: false, is_enabled: false,
};
const FLASH: AIModel = {
  id: 'm-flash', provider_id: 'p-gem', model_id: 'gemini-flash-test', display_name: 'Gemini Flash', effort: null,
  max_output_tokens: 16000, max_input_tokens: null, capabilities: ['structured_output', 'temperature'], input_cost_per_mtok: null,
  output_cost_per_mtok: null, allow_refusal_fallback: false, is_enabled: true,
};
const PRO: AIModel = { ...FLASH, id: 'm-pro', model_id: 'gemini-pro-test', display_name: 'Gemini Pro' };
const GW_MODEL: AIModel = {
  ...FLASH, id: 'm-gw', provider_id: 'p-gw', model_id: 'gw-test', display_name: 'Gateway model', capabilities: ['structured_output'],
  input_cost_per_mtok: '2.0000', output_cost_per_mtok: '10.0000',
};
const task = (key: string, name: string, steps: string[], model_pk: string | null): AITask => ({
  key, name, description: `About ${name}`, steps, model_pk, fallback_model_pk: null, temperature: null, max_output_tokens: null,
  timeout_seconds: 60, retry_count: 1, is_active: true,
});
const TASKS = [
  task('requirement_analysis', 'Requirement Analysis', ['AI analysis', 'Read documents'], 'm-flash'),
  task('quality_checking', 'Quality Checking', ['Quality check'], 'm-flash'),
  task('test_case_generation', 'Test Case Generation', [], null),
];
const NO_USAGE = {
  month_tokens: 0, monthly_token_limit: null, executions: 0, succeeded: 0, failed: 0, used_fallback: 0, avg_duration_ms: null, rows: [],
};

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
    vi.spyOn(endpoints, 'aiProviders').mockResolvedValue([GEMINI, GATEWAY]);
    vi.spyOn(endpoints, 'aiModels').mockResolvedValue([FLASH, PRO, GW_MODEL]);
    vi.spyOn(endpoints, 'aiTasks').mockResolvedValue(TASKS);
    vi.spyOn(endpoints, 'aiUsage').mockResolvedValue(NO_USAGE);
    vi.spyOn(endpoints, 'aiChanges').mockResolvedValue([]);
  });

  it('shows each kind of AI work with its model, and what it covers', async () => {
    signIn(['ai.configure']);
    vi.mocked(endpoints.aiTasks).mockResolvedValue([TASKS[0] as AITask, { ...(TASKS[1] as AITask), model_pk: null }, TASKS[2] as AITask]);
    const user = userEvent.setup();
    renderApp('/admin/ai');
    const table = await screen.findByRole('table', { name: 'AI tasks' });
    expect(within(table).getByText('Gemini · Gemini Flash')).toBeInTheDocument();
    expect(within(table).getByText('Not used yet')).toBeInTheDocument();
    expect(within(table).queryByText('Read documents')).not.toBeInTheDocument();
    await user.click(within(table).getByRole('button', { name: 'What Requirement Analysis covers' }));
    expect(within(table).getByText('Read documents')).toBeInTheDocument();
    // Work that is used but has no model is called out; unused work is not.
    expect(screen.getByText(/No model is set for Quality Checking, so/)).toBeInTheDocument();
  });

  it('shows a missing API key and tests a connection', async () => {
    signIn(['ai.configure']);
    const test = vi.spyOn(endpoints, 'testAiProvider').mockImplementation(() => {
      const tested = { ...GATEWAY, tested_at: new Date().toISOString(), test_ok: false, test_message: 'The key was rejected' };
      vi.mocked(endpoints.aiProviders).mockResolvedValue([GEMINI, tested]);
      return Promise.resolve(tested);
    });
    const user = userEvent.setup();
    renderApp('/admin/ai?tab=providers');
    const providers = await screen.findByRole('list', { name: 'Providers' });
    expect(within(providers).getByText('APP_SECRET_AI_KSA_GATEWAY missing')).toBeInTheDocument();
    // The server has not allowed the key to be sent to the gateway's host.
    expect(within(providers).getByText('gw.example.test not allowed')).toBeInTheDocument();
    expect(within(providers).getByText('Server allows: no hosts')).toBeInTheDocument();
    expect(within(providers).getAllByText('Not tested yet')).toHaveLength(2);
    await user.click(within(providers).getByRole('button', { name: 'Test connection to KSA gateway' }));
    expect(test).toHaveBeenCalledWith('p-gw');
    expect(await screen.findByText('The key was rejected')).toBeInTheDocument();
    // No price was entered for Gemini Flash.
    expect(within(screen.getByRole('table', { name: 'Models' })).getAllByText('Not set')).toHaveLength(2);
  });

  it('adds an external provider switched off, with only a secret name, and needs an approval reference above Internal', async () => {
    signIn(['ai.configure']);
    const create = vi.spyOn(endpoints, 'createAiProvider').mockResolvedValue(GATEWAY);
    const user = userEvent.setup();
    renderApp('/admin/ai');
    await user.click(await screen.findByRole('tab', { name: 'Providers and models' }));
    await user.click(await screen.findByRole('button', { name: '+ Add provider' }));
    const dialog = screen.getByRole('dialog');
    // Known types suggest their usual secret name and have no address to fill in.
    expect(within(dialog).getByLabelText('Secret name')).toHaveValue('AI_GEMINI');
    expect(within(dialog).queryByLabelText('Gateway URL')).not.toBeInTheDocument();
    await user.click(within(dialog).getByRole('combobox', { name: 'Type' }));
    await user.click(await screen.findByRole('option', { name: /In-region gateway/ }));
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

  it('sends a new model and fallback for approval, and warns when both come from one provider', async () => {
    signIn(['ai.configure']);
    vi.mocked(endpoints.aiProviders).mockResolvedValue([GEMINI, { ...GATEWAY, is_enabled: true }]);
    const save = vi.spyOn(endpoints, 'setAiTask').mockResolvedValue({
      task: TASKS[1] as AITask,
      pending: [{ ...REQUEST, action: 'set_fallback', summary: 'Use KSA gateway / Gateway model as the fallback for Quality Checking' }],
    });
    const user = userEvent.setup();
    renderApp('/admin/ai');
    await user.click(await screen.findByRole('button', { name: 'Change Quality Checking' }));
    const dialog = screen.getByRole('dialog');
    const choose = async (name: string) => {
      await user.click(within(dialog).getByRole('combobox', { name: 'Fallback model' }));
      await user.click(await screen.findByRole('option', { name }));
    };
    await user.click(within(dialog).getByRole('combobox', { name: 'Fallback model' }));
    // The main model cannot be its own fallback.
    expect(screen.queryByRole('option', { name: 'Gemini · Gemini Flash' })).not.toBeInTheDocument();
    await user.click(await screen.findByRole('option', { name: 'Gemini · Gemini Pro' }));
    expect(within(dialog).getByText(/Both models are from Gemini/)).toBeInTheDocument();
    await choose('KSA gateway · Gateway model');
    expect(within(dialog).queryByText(/Both models are from/)).not.toBeInTheDocument();
    expect(within(dialog).getByText(/fallback may only receive data up to Internal/)).toBeInTheDocument();
    await user.type(within(dialog).getByLabelText('Temperature (optional)'), '0.2');
    expect(within(dialog).getByText('Not used by Gateway model')).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: 'Save' }));
    expect(save).toHaveBeenCalledWith('quality_checking', {
      model_pk: 'm-flash', fallback_model_pk: 'm-gw', temperature: '0.2', max_output_tokens: null, timeout_seconds: 60,
      retry_count: 1, is_active: true,
    });
    expect(await screen.findByText(/Sent for approval: Use KSA gateway/)).toBeInTheDocument();
  }, 20000);

  it('asks before switching off a model that tasks use', async () => {
    signIn(['ai.configure']);
    const update = vi.spyOn(endpoints, 'updateAiModel')
      .mockRejectedValueOnce(new ApiError(409, 'conflict', 'In use', { tasks: ['Quality Checking'], can_confirm: true }, null))
      .mockResolvedValue({ ...FLASH, is_enabled: false });
    const user = userEvent.setup();
    renderApp('/admin/ai?tab=providers');
    await user.click(await screen.findByRole('switch', { name: 'Enable Gemini Flash' }));
    const dialog = await screen.findByRole('dialog', { name: 'Switch off Gemini Flash?' });
    expect(within(dialog).getByText(/Quality Checking uses it/)).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: 'Switch off' }));
    expect(update).toHaveBeenLastCalledWith('m-flash', { is_enabled: false, confirm_in_use: true });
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
    const row: AIUsageRow = {
      task: 'quality_checking', step: 'quality_check', provider_name: 'Gemini', provider_kind: 'gemini', model_id: 'small', calls: 2,
      succeeded: 1, failed: 1, fallback_calls: 0, input_tokens: 100, output_tokens: 50, cost_usd: '0', unpriced_calls: 1, avg_latency_ms: 2000,
    };
    vi.mocked(endpoints.aiUsage).mockResolvedValue({
      month_tokens: 1500, monthly_token_limit: 2000, executions: 4, succeeded: 4, failed: 0, used_fallback: 1, avg_duration_ms: 3400,
      rows: [row, {
        ...row, task: 'requirement_analysis', step: 'requirement_analysis', provider_name: 'KSA gateway', model_id: 'large', calls: 3,
        succeeded: 3, failed: 0, fallback_calls: 1, input_tokens: 1000, output_tokens: 350, cost_usd: '1.50', unpriced_calls: 0,
      }],
    });
    vi.mocked(endpoints.aiChanges).mockResolvedValue([
      { ...REQUEST, status: 'rejected', decided_by_name: 'Alex Admin', decision_note: 'No DPIA yet' },
    ]);
    const user = userEvent.setup();
    renderApp('/admin/ai?tab=usage');
    expect(await screen.findByText('1,500 of 2,000 tokens allowed this month')).toBeInTheDocument();
    expect(screen.getByRole('progressbar', { name: 'Monthly limit used' })).toHaveAttribute('aria-valuenow', '75');
    expect(screen.getByText('1 (25%)')).toBeInTheDocument();
    expect(screen.getByText('3.4 s')).toBeInTheDocument();
    // A model without a price is never shown as free.
    expect(screen.getByText('$1.50 + 1 without a price')).toBeInTheDocument();
    // The heaviest use comes first.
    expect(within(screen.getByRole('table', { name: 'AI usage' })).getAllByRole('row')[1]).toHaveTextContent('Requirement Analysis');
    expect(within(screen.getByRole('table', { name: 'AI usage' })).getByText('Price not set')).toBeInTheDocument();
    await user.click(screen.getByRole('combobox', { name: 'Show by' }));
    await user.click(await screen.findByRole('option', { name: 'Provider' }));
    expect(within(screen.getByRole('table', { name: 'AI usage' })).getAllByRole('row')[1]).toHaveTextContent('KSA gateway');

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

  it('deletes an unused provider after confirmation and blocks one that tasks use', async () => {
    signIn(['ai.configure']);
    const delProvider = vi.spyOn(endpoints, 'deleteAiProvider').mockResolvedValue();
    const user = userEvent.setup();
    renderApp('/admin/ai');

    await user.click(await screen.findByRole('tab', { name: 'Providers and models' }));
    const providers = await screen.findByRole('list', { name: 'Providers' });
    expect(within(providers).getByRole('button', { name: 'Delete Gemini' })).toBeDisabled();
    const models = screen.getByRole('table', { name: 'Models' });
    expect(within(models).getByRole('button', { name: 'Delete Gemini Flash' })).toBeDisabled();
    expect(within(models).getByRole('button', { name: 'Delete Gateway model' })).toBeEnabled();

    await user.click(within(providers).getByRole('button', { name: 'Delete KSA gateway' }));
    const dialog = await screen.findByRole('dialog', { name: 'Delete KSA gateway?' });
    expect(within(dialog).getByText(/Gateway model/)).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: 'Delete' }));
    expect(delProvider).toHaveBeenCalledWith('p-gw');
  });
});
