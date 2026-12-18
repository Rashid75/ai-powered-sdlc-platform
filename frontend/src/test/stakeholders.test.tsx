import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { endpoints } from '../shared/api/endpoints';
import type { Assignment, Me, Member, Question, Requirement, StakeholderOverview } from '../shared/api/types';
import { renderApp } from './renderApp';

vi.mock('../shared/api/system', () => ({
  getReady: () => Promise.resolve({ status: 'ok', checks: { database: 'ok' } }),
  getMeta: () =>
    Promise.resolve({ service: 'platform-api', version: '0.1.0', environment: 'local', api_version: 'v1' }),
}));

const me = (id: string, name: string): Me => ({
  user: { id, email: `${id}@example.test`, display_name: name, job_title: null, global_roles: [] },
  permissions: [],
  memberships: [],
  mfa_verified: false,
  auth_method: 'dev',
});

const REQ: Requirement = {
  id: 'r1', project_id: 'p1', key: 'CBP-REQ-008', title: 'Card limit change', description: 'Change a card limit.',
  business_objective: null, requirement_type: 'payment_workflow', template_id: 't1', stage: 'stakeholders',
  status: 'draft', priority: 'medium', owner_id: 'u-ba', owner_name: 'Bilal Analyst',
  current_version_label: '0.1', is_locked: false, completeness: 40, updated_at: '2026-12-16T10:00:00Z',
};

const MEMBERS: Member[] = [
  { user_id: 'u-ba', display_name: 'Bilal Analyst', email: 'ba@example.test', job_title: 'Business analyst', project_roles: ['business_analyst'] },
  { user_id: 'u-sec', display_name: 'Sam Secure', email: 'security@example.test', job_title: 'Security engineer', project_roles: ['security'] },
  { user_id: 'u-qa', display_name: 'Quinn Tester', email: 'qa@example.test', job_title: 'QA', project_roles: ['qa_engineer'] },
];

const row = (id: string, role: string, user: string, name: string, extra: Partial<Assignment>): Assignment => ({
  id, user_id: user, user_name: name, role, reason: `Template: ${role}`, origin: 'template', status: 'assigned',
  is_mandatory: true, responsibility: 'input', question_count: 0, respond_by: null, ...extra,
});

const OVERVIEW: StakeholderOverview = {
  assignments: [
    row('a1', 'business_analyst', 'u-ba', 'Bilal Analyst', { question_count: 2, respond_by: '2026-12-21' }),
    row('a2', 'security', 'u-sec', 'Sam Secure', { responsibility: 'approve', question_count: 3, respond_by: '2026-12-21' }),
    row('a3', 'qa_engineer', 'u-qa', 'Quinn Tester', { responsibility: 'review', is_mandatory: false, origin: 'ai', status: 'suggested' }),
  ],
  open_questions: 5, mandatory_open: 3, overdue: 0, open_conflicts: 0,
  template_name: 'Payment workflow', mandatory_roles: ['business_analyst', 'security'], approval_roles: ['security'],
  phase_roles: ['product_owner', 'business_analyst', 'compliance_officer', 'security', 'solution_architect', 'qa_engineer'],
  draft_questions: 5,
};

const question = (id: string, key: string, status: string, extra: Partial<Question> = {}): Question => ({
  id, key, text: `Question ${key}?`, rationale: 'Needed for the limits section.', owner_id: 'u-sec', owner_name: 'Sam Secure',
  suggested_role: 'security', due_date: '2026-12-21', is_mandatory: true, status, origin: 'ai', is_overdue: false,
  section: 'limits', answers: [], ...extra,
});

function signIn(user: Me, permissions: string[]) {
  window.sessionStorage.setItem('ai-sdlc.dev-user', user.user.email);
  vi.mocked(endpoints.authConfig).mockResolvedValue({ mode: 'local', dev_users: [] });
  vi.mocked(endpoints.me).mockResolvedValue(user);
  vi.mocked(endpoints.projectPermissions).mockResolvedValue(permissions);
}

describe('Stakeholders screen (mock 07)', () => {
  beforeEach(() => {
    vi.spyOn(endpoints, 'requirement').mockResolvedValue(REQ);
    vi.spyOn(endpoints, 'members').mockResolvedValue(MEMBERS);
    vi.spyOn(endpoints, 'stakeholders').mockResolvedValue(OVERVIEW);
  });

  it('shows the policy, responsibilities and question counts, then sends questions', async () => {
    signIn(me('u-ba', 'Bilal Analyst'), ['stakeholder.manage', 'requirement.edit']);
    const sendPlan = vi.spyOn(endpoints, 'sendPlan').mockResolvedValue({ sent: 5, recipients: 2, unassigned: [] });
    const move = vi.spyOn(endpoints, 'move').mockResolvedValue({ stage: 'discovery', status: 'in_clarification' });
    vi.spyOn(endpoints, 'questions').mockResolvedValue([]);
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=stakeholders');

    expect(await screen.findByText(/Payment workflow policy:/)).toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent('Business analyst, Security must take part; Security approve');
    const table = screen.getByRole('table', { name: 'Stakeholders' });
    expect(within(table).getAllByText('Mandatory')).toHaveLength(2);
    expect(within(table).getByText('Approve')).toBeInTheDocument();
    expect(within(table).getByText('Review')).toBeInTheDocument();
    expect(screen.getByText('3 stakeholders will receive 5 questions')).toBeInTheDocument();
    // Mandatory people cannot be unticked; optional ones can.
    expect(screen.getByRole('checkbox', { name: /Include Security/ })).toBeDisabled();
    await user.click(screen.getByRole('checkbox', { name: /Include Qa engineer/ }));
    expect(screen.getByText('2 stakeholders will receive 5 questions')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Send questions' }));
    expect(sendPlan).toHaveBeenCalledWith('r1', ['a1', 'a2']);
    expect(move).toHaveBeenCalledWith('r1', 'discovery', 'Sent 5 questions to stakeholders');
  });

  it('offers only business requirement phase roles when adding someone', async () => {
    signIn(me('u-ba', 'Bilal Analyst'), ['stakeholder.manage', 'requirement.edit']);
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=stakeholders');
    await user.click(await screen.findByRole('button', { name: '+ Add stakeholder' }));
    await user.click(screen.getByRole('combobox', { name: 'Role in this phase' }));
    const options = (await screen.findAllByRole('option')).map((o) => o.textContent);
    expect(options).toEqual(['Product owner', 'Business analyst', 'Compliance officer', 'Security', 'Solution architect', 'Qa engineer']);
  });

  it('lists who holds the chosen role, and says where to add one when nobody does', async () => {
    signIn(me('u-ba', 'Bilal Analyst'), ['stakeholder.manage', 'requirement.edit']);
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=stakeholders');
    await user.click(await screen.findByRole('button', { name: '+ Add stakeholder' }));
    await user.click(screen.getByRole('combobox', { name: 'Role in this phase' }));
    await user.click(await screen.findByRole('option', { name: 'Security' }));
    await user.click(screen.getByRole('combobox', { name: 'Person' }));
    const listbox = await screen.findByRole('listbox');
    expect(within(listbox).getAllByRole('option').map((o) => o.textContent)).toEqual([
      'Security in this project', 'Sam Secure',
      'Others in the project', 'Bilal Analyst · Business analyst', 'Quinn Tester · Qa engineer',
    ]);
    await user.keyboard('{Escape}');
    await user.click(screen.getByRole('combobox', { name: 'Role in this phase' }));
    await user.click(await screen.findByRole('option', { name: 'Compliance officer' }));
    expect(screen.getByText(/Nobody in this project is a Compliance officer/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'project members' })).toHaveAttribute('href', '/projects/p1');
  });

  it('hides management from people without the permission', async () => {
    signIn(me('u-sec', 'Sam Secure'), ['question.answer']);
    renderApp('/requirements/r1?tab=stakeholders');
    expect(await screen.findByRole('table', { name: 'Stakeholders' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '+ Add stakeholder' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Send questions' })).not.toBeInTheDocument();
  });
});

describe('Discovery board and question page (mocks 08, 10)', () => {
  beforeEach(() => {
    vi.spyOn(endpoints, 'requirement').mockResolvedValue({ ...REQ, stage: 'discovery', status: 'in_clarification' });
    vi.spyOn(endpoints, 'members').mockResolvedValue(MEMBERS);
    vi.spyOn(endpoints, 'comments').mockResolvedValue([]);
  });

  it('groups questions into three columns and sends in-app reminders', async () => {
    signIn(me('u-ba', 'Bilal Analyst'), ['stakeholder.manage', 'requirement.edit']);
    vi.spyOn(endpoints, 'questions').mockResolvedValue([
      question('q1', 'Q-01', 'open', { is_overdue: true }),
      question('q2', 'Q-02', 'answered'),
      question('q3', 'Q-03', 'confirmed', { is_mandatory: false }),
    ]);
    const remind = vi.spyOn(endpoints, 'remind').mockResolvedValue({ notified: 1 });
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=questions');

    expect(await screen.findByText('2 of 3 answered')).toBeInTheDocument();
    expect(within(screen.getByRole('region', { name: 'Open' })).getByText('Overdue')).toBeInTheDocument();
    expect(within(screen.getByRole('region', { name: 'Answered · needs BA check' })).getByText('Q-02')).toBeInTheDocument();
    expect(within(screen.getByRole('region', { name: 'Confirmed' })).getByText('Q-03')).toBeInTheDocument();
    // Workshops need calendar integration: shown, not usable, and not needed to continue.
    expect(screen.getByRole('button', { name: 'Schedule workshop' })).toBeDisabled();
    // Consolidate and every later stage stay locked until all questions are confirmed.
    expect(screen.getByRole('button', { name: 'Consolidate answers' })).toBeDisabled();
    expect(screen.getByText(/2 questions are not confirmed yet/)).toBeInTheDocument();
    const stepper = screen.getByRole('tablist', { name: 'Requirement stages' });
    for (const name of ['Consolidate', 'Generate', 'Validate', 'Approve', 'Handoff']) {
      expect(within(stepper).getByRole('tab', { name })).toBeDisabled();
    }
    expect(within(stepper).getByRole('tab', { name: 'Elicitation' })).toBeEnabled();

    await user.click(screen.getByRole('button', { name: 'Send reminders' }));
    expect(remind).toHaveBeenCalledWith('r1', ['q1']);
  });

  it('enables Consolidate answers once every question is confirmed, and redirects a locked link', async () => {
    signIn(me('u-ba', 'Bilal Analyst'), ['stakeholder.manage', 'requirement.edit']);
    const qs = vi.spyOn(endpoints, 'questions').mockResolvedValue([question('q1', 'Q-01', 'answered')]);
    const { unmount } = renderApp('/requirements/r1?tab=consolidate');
    expect(await screen.findByText(/Consolidate opens once every elicitation question is confirmed \(1 left\)/)).toBeInTheDocument();
    expect(await screen.findByRole('region', { name: 'Open' })).toBeInTheDocument();
    unmount();

    qs.mockResolvedValue([question('q1', 'Q-01', 'confirmed'), question('q2', 'Q-02', 'closed')]);
    renderApp('/requirements/r1?tab=discovery');
    expect(await screen.findByText('All questions are confirmed.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Consolidate answers' })).toBeEnabled();
    // The tab itself opens when "Consolidate answers" moves the requirement forward.
    expect(within(screen.getByRole('tablist', { name: 'Requirement stages' })).getByRole('tab', { name: 'Consolidate' })).toBeDisabled();
  });

  it('lets the analyst confirm an answer on the question page', async () => {
    signIn(me('u-ba', 'Bilal Analyst'), ['stakeholder.manage']);
    vi.spyOn(endpoints, 'questions').mockResolvedValue([question('q2', 'Q-02', 'answered', {
      answers: [{ id: 'a1', author_name: 'Sam Secure', body: 'Above SAR 50,000.', is_accepted: false, created_at: '2026-12-16T10:00:00Z' }],
    })]);
    const confirm = vi.spyOn(endpoints, 'confirmAnswer').mockResolvedValue({});
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=discovery&q=q2');

    expect(await screen.findByText('Needed for the limits section.', { exact: false })).toBeInTheDocument();
    expect(screen.getByText('Drafted by AI, sent by a person')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Confirm answer' }));
    expect(confirm).toHaveBeenCalledWith('r1', 'q2', 'a1');
  });

  it('shows the question owner the answer box but not management actions', async () => {
    signIn(me('u-sec', 'Sam Secure'), ['question.answer']);
    vi.spyOn(endpoints, 'questions').mockResolvedValue([question('q1', 'Q-01', 'open', { options: ['SAR 10,000', 'SAR 50,000'] })]);
    const answer = vi.spyOn(endpoints, 'answer').mockResolvedValue({});
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=discovery&q=q1');

    await user.click(await screen.findByRole('radio', { name: 'SAR 50,000' }));
    await user.type(screen.getByRole('textbox', { name: 'Details' }), 'Per the card policy.');
    await user.click(screen.getByRole('button', { name: 'Submit answer' }));
    expect(answer).toHaveBeenCalledWith('r1', 'q1', 'Per the card policy.', 'SAR 50,000');
    expect(screen.queryByRole('button', { name: 'Reassign' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Attach evidence' })).toBeDisabled();
  }, 15000);
});
