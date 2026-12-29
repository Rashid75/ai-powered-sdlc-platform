import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { endpoints } from '../shared/api/endpoints';
import type { ChangeRequest, Gate, Item, Me, Requirement, Review } from '../shared/api/types';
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

    // The comment is a multi-line box: each line becomes a requested change.
    const comment = screen.getByRole('textbox', { name: /Comment \(required/ });
    expect(comment.tagName).toBe('TEXTAREA');
    expect(screen.getByText(/each becomes a checklist item/)).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Approve' }));
    expect(decide).toHaveBeenCalledWith('r1', 'rv1', 'approved', undefined);
  });

  it('lists requested changes on Generate and ticks one off with what changed', async () => {
    window.sessionStorage.setItem('ai-sdlc.dev-user', 'po@example.test');
    vi.spyOn(endpoints, 'requirement').mockResolvedValue({ ...REQ, stage: 'generation', status: 'changes_requested', is_locked: false });
    vi.mocked(endpoints.me).mockResolvedValue({ ...ME, user: { ...ME.user, id: 'u-ba', display_name: 'Bilal Analyst' } });
    vi.spyOn(endpoints, 'items').mockResolvedValue([]);
    vi.spyOn(endpoints, 'quality').mockResolvedValue([]);
    vi.spyOn(endpoints, 'agentRuns').mockResolvedValue([]);
    vi.mocked(endpoints.projectPermissions).mockResolvedValue(['requirement.edit']);
    const change: ChangeRequest = {
      id: 'c1', review_id: 'rv1', version_label: '0.2', stage: 'signoff', text: 'Rename US-002',
      status: 'open', resolution: null, resolved_by_name: null, resolved_at: null,
      requested_by_name: 'Omar Owner', created_at: '2026-12-01T10:00:00Z',
    };
    vi.spyOn(endpoints, 'changeRequests').mockResolvedValue([change]);
    const resolve = vi.spyOn(endpoints, 'resolveChange').mockResolvedValue({ ...change, status: 'done', resolution: 'Renamed it' });
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=generate');

    expect(await screen.findByText('Requested changes · 0 of 1 done')).toBeInTheDocument();
    expect(screen.getByText('Asked by Omar Owner in sign-off of v0.2')).toBeInTheDocument();
    await user.click(screen.getByRole('checkbox', { name: 'Done: Rename US-002' }));
    const done = screen.getByRole('button', { name: 'Mark done' });
    expect(done).toBeDisabled();
    await user.type(screen.getByRole('textbox', { name: 'What did you change?' }), 'Renamed it');
    await user.click(done);
    expect(resolve).toHaveBeenCalledWith('r1', 'c1', true, 'Renamed it');
  });

  it('does not let the reviewer who asked for a change mark it as done', async () => {
    window.sessionStorage.setItem('ai-sdlc.dev-user', 'po@example.test');
    vi.spyOn(endpoints, 'requirement').mockResolvedValue({ ...REQ, stage: 'generation', status: 'changes_requested', is_locked: false });
    vi.spyOn(endpoints, 'items').mockResolvedValue([]);
    vi.spyOn(endpoints, 'quality').mockResolvedValue([]);
    vi.spyOn(endpoints, 'agentRuns').mockResolvedValue([]);
    vi.mocked(endpoints.projectPermissions).mockResolvedValue(['requirement.edit']);
    vi.spyOn(endpoints, 'changeRequests').mockResolvedValue([{
      id: 'c1', review_id: 'rv1', version_label: '0.2', stage: 'review', text: 'Rename US-002',
      status: 'open', resolution: null, resolved_by_name: null, resolved_at: null,
      requested_by_name: 'Omar Owner', created_at: '2026-12-01T10:00:00Z',
    }]);
    renderApp('/requirements/r1?tab=generate');

    expect(await screen.findByText('Only Bilal Analyst, who owns this requirement, can mark these as done.')).toBeInTheDocument();
    expect(screen.getByRole('checkbox', { name: 'Done: Rename US-002' })).toBeDisabled();
  });

  it('guides the confirmer on Generate: progress, who confirms, and one list to confirm', async () => {
    window.sessionStorage.setItem('ai-sdlc.dev-user', 'po@example.test');
    const item = (id: string, key: string, type: string, extra: Partial<Item> = {}): Item => ({
      id, item_type: type, key, title: `Item ${key}`, body: { detail: `Text of ${key}` }, section: null,
      confirmation_state: 'ai_suggestion', origin: 'ai', parent_id: null, confidence: 0.8,
      confirmed_by_name: null, created_by: 'u-ba', sources: [], ...extra,
    });
    vi.spyOn(endpoints, 'requirement').mockResolvedValue({ ...REQ, stage: 'generation', status: 'draft', is_locked: false });
    vi.spyOn(endpoints, 'items').mockResolvedValue([
      item('i1', 'BR-01', 'business_rule'), item('i2', 'NFR-001', 'nfr', { body: { target: 'Under 10 s' } }),
      item('i3', 'ASM-001', 'assumption', { confirmation_state: 'stakeholder_confirmed' }),
    ]);
    vi.spyOn(endpoints, 'quality').mockResolvedValue([]);
    vi.spyOn(endpoints, 'agentRuns').mockResolvedValue([]);
    vi.spyOn(endpoints, 'changeRequests').mockResolvedValue([]);
    vi.spyOn(endpoints, 'confirmation').mockResolvedValue({
      total: 3, pending: 2, min_quality_score: 80,
      people: [
        { user_id: 'u-po', name: 'Omar Owner', roles: ['product_owner'] },
        { user_id: 'u-qa', name: 'Quinn Tester', roles: ['qa_engineer'] },
      ],
    });
    vi.mocked(endpoints.projectPermissions).mockResolvedValue(['requirement.confirm', 'requirement.edit']);
    const confirm = vi.spyOn(endpoints, 'confirmItems').mockResolvedValue([]);
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=generate');

    const guide = await screen.findByLabelText('Next step');
    expect(guide).toHaveTextContent('Next step: confirm the generated items');
    expect(guide).toHaveTextContent('Items confirmed · 1 of 3');
    expect(guide).toHaveTextContent('Quality score · not checked (sign-off needs 80)');
    expect(guide).toHaveTextContent('Quinn Tester (qa engineer)');

    await user.click(within(guide).getByRole('button', { name: 'Review and confirm items (2)' }));
    const dialog = await screen.findByRole('dialog', { name: 'Confirm the generated items' });
    expect(within(dialog).getByText('Target: Under 10 s')).toBeInTheDocument();
    await user.click(within(dialog).getByRole('checkbox', { name: 'Confirm NFR-001' }));
    await user.click(within(dialog).getByRole('button', { name: 'Confirm (1)' }));
    expect(confirm).toHaveBeenCalledWith('r1', ['i1']);
  });

  it('heads the acceptance criteria of the chosen story with their count', async () => {
    window.sessionStorage.setItem('ai-sdlc.dev-user', 'po@example.test');
    const item = (id: string, key: string, type: string, parent: string | null, body: Record<string, string>): Item => ({
      id, item_type: type, key, title: `Item ${key}`, body, section: null, confirmation_state: 'stakeholder_confirmed', origin: 'ai',
      parent_id: parent, confidence: 0.8, confirmed_by_name: null, created_by: 'u-ba', sources: [],
    });
    const gwt = { given: 'a learner', when: 'they open it', then: 'it shows' };
    vi.spyOn(endpoints, 'requirement').mockResolvedValue({ ...REQ, stage: 'generation', status: 'draft', is_locked: false });
    vi.spyOn(endpoints, 'items').mockResolvedValue([
      item('s1', 'US-001', 'user_story', null, {}), item('s2', 'US-002', 'user_story', null, {}),
      item('a1', 'AC-001', 'acceptance_criterion', 's1', gwt),
      item('a2', 'AC-002', 'acceptance_criterion', 's2', gwt), item('a3', 'AC-003', 'acceptance_criterion', 's2', gwt),
    ]);
    vi.spyOn(endpoints, 'quality').mockResolvedValue([]);
    vi.spyOn(endpoints, 'agentRuns').mockResolvedValue([]);
    vi.spyOn(endpoints, 'changeRequests').mockResolvedValue([]);
    vi.spyOn(endpoints, 'confirmation').mockResolvedValue({ total: 5, pending: 0, min_quality_score: 80, people: [] });
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=generate');

    expect(await screen.findByRole('heading', { name: 'Acceptance criteria · 1' })).toBeInTheDocument();
    expect(screen.getByText(/^1 acceptance criterion ·/)).toBeInTheDocument();
    await user.click(screen.getByText(/^2 acceptance criteria ·/));
    expect(screen.getByRole('heading', { name: 'Acceptance criteria · 2' })).toBeInTheDocument();
  });

  it('says why a part of the specification is empty and opens the question behind it', async () => {
    window.sessionStorage.setItem('ai-sdlc.dev-user', 'po@example.test');
    vi.spyOn(endpoints, 'requirement').mockResolvedValue({ ...REQ, stage: 'generation', status: 'draft', is_locked: false });
    vi.spyOn(endpoints, 'items').mockResolvedValue([]);
    vi.spyOn(endpoints, 'quality').mockResolvedValue([]);
    vi.spyOn(endpoints, 'agentRuns').mockResolvedValue([{ id: 'run1', agent_key: 'requirement_engineer', status: 'succeeded' }] as never);
    vi.spyOn(endpoints, 'changeRequests').mockResolvedValue([]);
    vi.spyOn(endpoints, 'questions').mockResolvedValue([
      { id: 'q4', key: 'Q-04', section: 'nfrs', status: 'confirmed', final_answer: 'teste', text: 'Targets?', answers: [] },
    ] as never);
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=generate');

    await user.click(await screen.findByRole('tab', { name: 'NFRs & constraints' }));
    expect(await screen.findByText(/Q-04 has no usable answer \(“teste”\)/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Open Q-04' })).toBeInTheDocument();
  });

  it('confirms a whole tab at once and keeps large confirm lists folded and searchable', async () => {
    window.sessionStorage.setItem('ai-sdlc.dev-user', 'po@example.test');
    const rule = (n: number, createdBy = 'u-ba'): Item => ({
      id: `r${n}`, item_type: 'business_rule', key: `BR-${String(n).padStart(2, '0')}`, title: `Rule ${n}`,
      body: { detail: n === 7 ? 'Keep audit records for 7 years' : `Rule text ${n}` }, section: null,
      confirmation_state: 'ai_suggestion', origin: 'ai', parent_id: null, confidence: 0.8,
      confirmed_by_name: null, created_by: createdBy, sources: [],
    });
    const items = [...Array.from({ length: 9 }, (_, n) => rule(n + 1)), rule(10, 'u-po')];
    vi.spyOn(endpoints, 'requirement').mockResolvedValue({ ...REQ, stage: 'generation', status: 'draft', is_locked: false });
    vi.spyOn(endpoints, 'items').mockResolvedValue(items);
    vi.spyOn(endpoints, 'quality').mockResolvedValue([]);
    vi.spyOn(endpoints, 'agentRuns').mockResolvedValue([]);
    vi.spyOn(endpoints, 'changeRequests').mockResolvedValue([]);
    vi.spyOn(endpoints, 'confirmation').mockResolvedValue({ total: 10, pending: 10, min_quality_score: 80, people: [] });
    vi.mocked(endpoints.projectPermissions).mockResolvedValue(['requirement.confirm', 'requirement.edit']);
    const confirm = vi.spyOn(endpoints, 'confirmItems').mockResolvedValue([]);
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=generate');

    // The tab's Confirm all leaves out the one from the person's own AI run.
    await user.click(await screen.findByRole('tab', { name: 'Requirements, rules & edge cases' }));
    expect(screen.getByText(/1 from your own AI run stay for someone else/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Confirm all (9)' }));
    expect(confirm).toHaveBeenLastCalledWith('r1', items.slice(0, 9).map((i) => i.id));

    // Ten items: the dialog starts with its groups folded, and a search opens the matches.
    await user.click(screen.getByRole('button', { name: 'Review and confirm items (9)' }));
    const dialog = await screen.findByRole('dialog', { name: 'Confirm the generated items' });
    const group = within(dialog).getByRole('button', { name: /Business rules/ });
    expect(group).toHaveAttribute('aria-expanded', 'false');
    expect(within(dialog).queryByRole('checkbox', { name: 'Confirm BR-01' })).not.toBeInTheDocument();
    await user.type(within(dialog).getByRole('textbox', { name: 'Find items' }), 'audit');
    expect(within(dialog).getByRole('checkbox', { name: 'Confirm BR-07' })).toBeInTheDocument();
    expect(within(dialog).queryByRole('checkbox', { name: 'Confirm BR-01' })).not.toBeInTheDocument();
  });

  it('shows the quality check running from the click until the new score arrives', async () => {
    window.sessionStorage.setItem('ai-sdlc.dev-user', 'po@example.test');
    vi.spyOn(endpoints, 'requirement').mockResolvedValue({ ...REQ, stage: 'generation', status: 'draft', is_locked: false });
    vi.spyOn(endpoints, 'items').mockResolvedValue([]);
    vi.spyOn(endpoints, 'quality').mockResolvedValue([]);
    vi.spyOn(endpoints, 'agentRuns').mockResolvedValue([]);
    vi.spyOn(endpoints, 'changeRequests').mockResolvedValue([]);
    vi.mocked(endpoints.projectPermissions).mockResolvedValue(['requirement.edit', 'requirement.analyze']);
    // Starting the run never answers here, so the screen stays in its loading state.
    const start = vi.spyOn(endpoints, 'runAgent').mockReturnValue(new Promise(() => undefined));
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=generate');

    await user.click(await screen.findByRole('button', { name: 'Re-run check' }));
    expect(start).toHaveBeenCalledWith('r1', 'quality_checker');
    expect(screen.getAllByRole('button', { name: 'Checking…' })[0]).toBeDisabled();
    expect(screen.getByRole('tab', { name: 'Quality' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('status')).toHaveTextContent('The Quality Checker is scoring the specification');
  });

  it('adds the business objective after creation from Intake', async () => {
    window.sessionStorage.setItem('ai-sdlc.dev-user', 'po@example.test');
    vi.spyOn(endpoints, 'requirement').mockResolvedValue({ ...REQ, stage: 'generation', status: 'draft', is_locked: false, business_objective: null });
    vi.spyOn(endpoints, 'project').mockResolvedValue({ id: 'p1', data_classification: 'internal' } as never);
    vi.spyOn(endpoints, 'reviews').mockResolvedValue([]);
    vi.spyOn(endpoints, 'documents').mockResolvedValue([]);
    vi.mocked(endpoints.projectPermissions).mockResolvedValue(['requirement.edit']);
    const update = vi.spyOn(endpoints, 'updateRequirement').mockResolvedValue({} as never);
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=intake');

    expect(await screen.findByText(/Not set yet/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Add business objective' }));
    const dialog = await screen.findByRole('dialog', { name: 'Business objective' });
    await user.type(within(dialog).getByRole('textbox', { name: 'Business objective' }), '  Cut lost-card calls by 50%  ');
    await user.click(within(dialog).getByRole('button', { name: 'Save' }));
    expect(update).toHaveBeenCalledWith('r1', { business_objective: 'Cut lost-card calls by 50%' });
  });

  it('tells whoever ran the AI who else must confirm, with no confirm button', async () => {
    window.sessionStorage.setItem('ai-sdlc.dev-user', 'ba@example.test');
    vi.mocked(endpoints.me).mockResolvedValue({
      user: { id: 'u-ba', email: 'ba@example.test', display_name: 'Bilal Analyst', job_title: null, global_roles: [] },
      permissions: [], memberships: [], mfa_verified: false, auth_method: 'dev',
    });
    vi.spyOn(endpoints, 'requirement').mockResolvedValue({ ...REQ, stage: 'generation', status: 'draft', is_locked: false });
    vi.spyOn(endpoints, 'items').mockResolvedValue([{
      id: 'i1', item_type: 'business_rule', key: 'BR-01', title: 'Rule', body: { detail: 'A rule' }, section: null,
      confirmation_state: 'ai_suggestion', origin: 'ai', parent_id: null, confidence: 0.8,
      confirmed_by_name: null, created_by: 'u-ba', sources: [],
    }]);
    vi.spyOn(endpoints, 'quality').mockResolvedValue([]);
    vi.spyOn(endpoints, 'agentRuns').mockResolvedValue([]);
    vi.spyOn(endpoints, 'changeRequests').mockResolvedValue([]);
    vi.spyOn(endpoints, 'confirmation').mockResolvedValue({
      total: 1, pending: 1, min_quality_score: 80, people: [{ user_id: 'u-po', name: 'Omar Owner', roles: ['product_owner'] }],
    });
    vi.mocked(endpoints.projectPermissions).mockResolvedValue(['requirement.confirm', 'requirement.edit']);
    renderApp('/requirements/r1?tab=generate');

    const guide = await screen.findByLabelText('Next step');
    expect(guide).toHaveTextContent('You ran the AI, so you cannot confirm its suggestions.');
    expect(guide).toHaveTextContent('Who can confirm: Omar Owner (product owner). They see it in My tasks.');
    expect(within(guide).queryByRole('button')).not.toBeInTheDocument();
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
    vi.spyOn(endpoints, 'changeRequests').mockResolvedValue([]);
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

  it('hands off an approved baseline without a delivery tool', async () => {
    window.sessionStorage.setItem('ai-sdlc.dev-user', 'po@example.test');
    vi.spyOn(endpoints, 'requirement').mockResolvedValue({ ...REQ, status: 'approved', current_version_label: '1.0' });
    vi.spyOn(endpoints, 'items').mockResolvedValue([]);
    vi.spyOn(endpoints, 'decisions').mockResolvedValue([]);
    vi.spyOn(endpoints, 'handoffs').mockResolvedValue([]);
    vi.mocked(endpoints.projectPermissions).mockResolvedValue(['requirement.edit']);
    const handoff = vi.spyOn(endpoints, 'handoff').mockResolvedValue({});
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=handoff');

    expect(await screen.findByText(/Baseline v1.0 approved and locked/)).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Delivery tool' })).toBeInTheDocument();
    expect(screen.queryByText(/Jira/)).not.toBeInTheDocument();
    expect(screen.getByText('Not connected yet; not required to hand off')).toBeInTheDocument();
    await user.click(screen.getByRole('radio', { name: 'No · straight to build' }));
    await user.click(screen.getByRole('button', { name: 'Hand off package' }));
    expect(handoff).toHaveBeenCalledWith('r1', 'Next step: Straight to build');
  });
});

describe('Editing a requirement item', () => {
  beforeEach(() => {
    vi.mocked(endpoints.authConfig).mockResolvedValue({ mode: 'local', dev_users: [] });
    vi.mocked(endpoints.me).mockResolvedValue({ ...ME, user: { ...ME.user, id: 'u-ba', display_name: 'Bilal Analyst' } });
  });

  it('edits a confirmed story and warns it goes back to draft', async () => {
    window.sessionStorage.setItem('ai-sdlc.dev-user', 'ba@example.test');
    const story: Item = {
      id: 'i1', item_type: 'user_story', key: 'US-002', title: 'Audit every download',
      body: { as_a: 'auditor', i_want: 'downloads logged', so_that: 'we can prove access' }, section: null,
      confirmation_state: 'stakeholder_confirmed', origin: 'ai', parent_id: null, confidence: 0.9,
      confirmed_by_name: 'Omar Owner', created_by: 'u-ba', sources: [],
    };
    vi.spyOn(endpoints, 'requirement').mockResolvedValue({ ...REQ, stage: 'generation', status: 'changes_requested', is_locked: false });
    vi.spyOn(endpoints, 'items').mockResolvedValue([story]);
    vi.mocked(endpoints.projectPermissions).mockResolvedValue(['requirement.edit']);
    const update = vi.spyOn(endpoints, 'updateItem').mockResolvedValue({ ...story, confirmation_state: 'draft' });
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=items');

    await user.click(await screen.findByRole('button', { name: 'Edit US-002' }));
    expect(screen.getByText(/back to draft/)).toBeInTheDocument();
    const title = screen.getByRole('textbox', { name: 'Title' });
    await user.clear(title);
    await user.type(title, 'Compliance officer audits every download');
    const asA = screen.getByRole('textbox', { name: 'As a' });
    await user.clear(asA);
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled();
    await user.type(asA, 'compliance officer');
    await user.click(screen.getByRole('button', { name: 'Save' }));
    expect(update).toHaveBeenCalledWith('r1', 'i1', {
      title: 'Compliance officer audits every download',
      body: { as_a: 'compliance officer', i_want: 'downloads logged', so_that: 'we can prove access' },
    });
  }, 20000);
});

describe('Validate after a second review round', () => {
  it('shows each reviewer their newest review, not the old changes request', async () => {
    vi.mocked(endpoints.authConfig).mockResolvedValue({ mode: 'local', dev_users: [] });
    vi.mocked(endpoints.me).mockResolvedValue(ME);
    window.sessionStorage.setItem('ai-sdlc.dev-user', 'po@example.test');
    vi.spyOn(endpoints, 'requirement').mockResolvedValue({ ...REQ, stage: 'validation', is_locked: false });
    vi.spyOn(endpoints, 'changeRequests').mockResolvedValue([]);
    // Newest first, as the API lists them.
    vi.spyOn(endpoints, 'reviews').mockResolvedValue([
      { ...REVIEW, id: 'rv2', kind: 'review', created_at: '2026-12-02T10:00:00Z' },
      { ...REVIEW, id: 'rv1', kind: 'review', decision: 'changes_requested', comment: 'Rename US-002', created_at: '2026-12-01T10:00:00Z' },
    ]);
    vi.spyOn(endpoints, 'items').mockResolvedValue([]);
    vi.spyOn(endpoints, 'members').mockResolvedValue([]);
    vi.mocked(endpoints.projectPermissions).mockResolvedValue(['review.submit']);
    renderApp('/requirements/r1?tab=validate');

    expect(await screen.findByRole('button', { name: 'Approve from Product owner' })).toBeInTheDocument();
    expect(screen.getByText('Product owner · Omar Owner · Pending')).toBeInTheDocument();
    expect(screen.queryByText('Rename US-002')).not.toBeInTheDocument();
  });
});

describe('Rejecting at sign-off', () => {
  beforeEach(() => {
    vi.mocked(endpoints.authConfig).mockResolvedValue({ mode: 'local', dev_users: [] });
    vi.mocked(endpoints.me).mockResolvedValue(ME);
    window.sessionStorage.setItem('ai-sdlc.dev-user', 'po@example.test');
    vi.spyOn(endpoints, 'gate').mockResolvedValue(GATE);
    vi.spyOn(endpoints, 'quality').mockResolvedValue([]);
  });

  it('asks to confirm, with the reason, before rejecting permanently', async () => {
    vi.spyOn(endpoints, 'requirement').mockResolvedValue(REQ);
    vi.spyOn(endpoints, 'reviews').mockResolvedValue([REVIEW]);
    const decide = vi.spyOn(endpoints, 'decide').mockResolvedValue({ ...REVIEW, decision: 'rejected' });
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=approve');

    await user.click(await screen.findByRole('button', { name: 'Reject' }));
    expect(screen.getByText('Reject v0.2 permanently?')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Reject permanently' })).toBeDisabled();
    await user.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(decide).not.toHaveBeenCalled();

    await user.type(await screen.findByRole('textbox', { name: /Comment \(required/ }), 'Out of scope for 2027');
    await user.click(screen.getByRole('button', { name: 'Reject' }));
    expect(screen.getByText(/Out of scope for 2027/, { selector: 'p' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Reject permanently' }));
    expect(decide).toHaveBeenCalledWith('r1', 'rv1', 'rejected', 'Out of scope for 2027');
  });

  it('shows who rejected it, when and why on every tab', async () => {
    vi.spyOn(endpoints, 'requirement').mockResolvedValue({ ...REQ, status: 'rejected', is_locked: false });
    vi.spyOn(endpoints, 'reviews').mockResolvedValue([{
      ...REVIEW, kind: 'signoff', decision: 'rejected', comment: 'Out of scope for 2027\nReplaced by REQ-004',
      decided_at: '2026-12-19T10:00:00Z', mfa_verified: true,
    }]);
    renderApp('/requirements/r1?tab=approve');

    expect(await screen.findByText(/Rejected at sign-off by Omar Owner \(Product owner\) on/)).toBeInTheDocument();
    const alert = screen.getAllByRole('alert').find((a) => a.textContent?.includes('Rejected at sign-off'));
    expect(alert).toHaveTextContent('Out of scope for 2027');
    expect(alert).toHaveTextContent('Replaced by REQ-004');
    expect(alert).toHaveTextContent('create a new requirement');
  });
});
