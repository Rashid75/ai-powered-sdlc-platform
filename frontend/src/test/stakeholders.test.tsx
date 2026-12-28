import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { endpoints } from '../shared/api/endpoints';
import type { AgentRun, Assignment, Conflict, Item, Me, Member, Question, Requirement, StakeholderOverview } from '../shared/api/types';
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
    await user.click(screen.getByRole('checkbox', { name: /Include QA engineer/ }));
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
    expect(options).toEqual(['Product owner', 'Business analyst', 'Compliance officer', 'Security', 'Solution architect', 'QA engineer']);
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
      'Others in the project', 'Bilal Analyst · Business analyst', 'Quinn Tester · QA engineer',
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
    expect(within(screen.getByRole('region', { name: 'In review · owner confirms' })).getByText('Q-02')).toBeInTheDocument();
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

  it('filters the board by text, assignee, need and due date', async () => {
    signIn(me('u-ba', 'Bilal Analyst'), ['stakeholder.manage', 'requirement.edit']);
    vi.spyOn(endpoints, 'questions').mockResolvedValue([
      question('q1', 'Q-01', 'open', { text: 'Which currencies are supported?', is_overdue: true }),
      question('q2', 'Q-02', 'open', { owner_id: 'u-ba', owner_name: 'Bilal Analyst', is_mandatory: false, due_date: null }),
      question('q3', 'Q-03', 'confirmed', { text: 'What is the daily limit?' }),
    ]);
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=questions');
    let filters = await screen.findByRole('search', { name: 'Filter questions' });
    const board = () => screen.getAllByRole('button', { name: /^Open Q-/ }).map((b) => b.getAttribute('aria-label'));
    // It opens on the signed-in person's own questions; anyone's are one click away.
    expect(within(filters).getByRole('switch', { name: 'Mine and my reviews' })).toBeChecked();
    expect(within(filters).getByRole('combobox', { name: 'Assigned to' })).toHaveTextContent('Me, and my reviews');
    expect(board()).toEqual(['Open Q-02']);
    await user.click(within(filters).getByRole('button', { name: 'Clear' }));
    expect(board()).toEqual(['Open Q-01', 'Open Q-02', 'Open Q-03']);
    // Choosing someone else switches "Mine and my reviews" off.
    await user.click(within(filters).getByRole('switch', { name: 'Mine and my reviews' }));
    await user.click(within(filters).getByRole('combobox', { name: 'Assigned to' }));
    await user.click(screen.getByRole('option', { name: 'Sam Secure' }));
    expect(within(filters).getByRole('switch', { name: 'Mine and my reviews' })).not.toBeChecked();
    expect(board()).toEqual(['Open Q-01', 'Open Q-03']);
    // The choice is still there after opening a question and coming back.
    await user.click(screen.getByRole('button', { name: 'Open Q-01' }));
    await user.click(await screen.findByRole('tab', { name: 'Elicitation' }));
    await waitFor(() => expect(board()).toEqual(['Open Q-01', 'Open Q-03']));
    await user.click(within(screen.getByRole('search', { name: 'Filter questions' })).getByRole('button', { name: 'Clear' }));
    filters = screen.getByRole('search', { name: 'Filter questions' });

    await user.type(within(filters).getByRole('textbox', { name: 'Search questions' }), 'currenc');
    expect(board()).toEqual(['Open Q-01']);
    expect(within(filters).getByText('Showing 1 of 3')).toBeInTheDocument();
    await user.click(within(filters).getByRole('button', { name: 'Clear' }));

    await user.click(within(filters).getByRole('switch', { name: 'Mine and my reviews' }));
    expect(board()).toEqual(['Open Q-02']);
    await user.click(within(filters).getByRole('switch', { name: 'Mine and my reviews' }));

    await user.click(within(filters).getByRole('combobox', { name: 'Due' }));
    await user.click(screen.getByRole('option', { name: 'Overdue' }));
    expect(board()).toEqual(['Open Q-01']);
    await user.click(within(filters).getByRole('combobox', { name: 'Due' }));
    await user.click(screen.getByRole('option', { name: 'No due date' }));
    expect(board()).toEqual(['Open Q-02']);
    // Progress counts still describe every question, not just the filtered ones.
    expect(screen.getByText('1 of 3 answered')).toBeInTheDocument();
  });

  it('starts on what is mine to answer or to review, and marks what waits for my review', async () => {
    signIn(me('u-ba', 'Bilal Analyst'), ['stakeholder.manage']);
    vi.spyOn(endpoints, 'questions').mockResolvedValue([
      question('q1', 'Q-01', 'confirmed', { owner_id: 'u-ba', owner_name: 'Bilal Analyst' }),
      question('q2', 'Q-02', 'answered', { confirmer_id: 'u-ba', confirmer_name: 'Bilal Analyst' }),
      question('q3', 'Q-03', 'answered', { confirmer_id: 'u-qa', confirmer_name: 'Quinn Tester' }),
      question('q4', 'Q-04', 'open', { confirmer_id: 'u-ba', confirmer_name: 'Bilal Analyst' }),
    ]);
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=discovery');
    const filters = await screen.findByRole('search', { name: 'Filter questions' });
    const board = () => screen.getAllByRole('button', { name: /^Open Q-/ }).map((b) => b.getAttribute('aria-label'));
    // Q-03 waits for Quinn and Q-04 is still being answered.
    expect(board()).toEqual(['Open Q-02', 'Open Q-01']);
    await user.click(within(filters).getByRole('button', { name: 'Clear' }));
    expect(board()).toHaveLength(4);
    expect(screen.getAllByText('Waiting for your review')).toHaveLength(1);
    expect(within(screen.getByRole('button', { name: 'Open Q-02' })).getByText('Waiting for your review')).toBeInTheDocument();
  });

  it('adds a question on the board and sends it straight to the chosen person', async () => {
    signIn(me('u-ba', 'Bilal Analyst'), ['stakeholder.manage', 'requirement.edit']);
    vi.spyOn(endpoints, 'questions').mockResolvedValue([question('q1', 'Q-01', 'open')]);
    vi.spyOn(endpoints, 'templates').mockResolvedValue([]);
    const create = vi.spyOn(endpoints, 'createQuestion').mockResolvedValue(question('q7', 'Q-07', 'draft'));
    const send = vi.spyOn(endpoints, 'sendQuestions').mockResolvedValue([]);
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=questions');

    await user.click(await screen.findByRole('button', { name: '+ Add question' }));
    const dialog = screen.getByRole('dialog', { name: 'Add your own question' });
    await user.type(within(dialog).getByRole('textbox', { name: 'Question' }), 'Must the PDF be in Arabic too?');
    // Sending needs a person; a draft does not.
    expect(within(dialog).getByRole('button', { name: 'Add and send' })).toBeDisabled();
    expect(within(dialog).getByRole('button', { name: 'Save as draft' })).toBeEnabled();
    await user.click(within(dialog).getByRole('combobox', { name: 'Who should answer (optional)' }));
    await user.click(await screen.findByRole('option', { name: /Quinn Tester/ }));
    await user.click(within(dialog).getByRole('checkbox', { name: /Mandatory/ }));
    await user.click(within(dialog).getByRole('button', { name: 'Add and send' }));
    expect(create).toHaveBeenCalledWith('r1', {
      text: 'Must the PDF be in Arabic too?', rationale: null, section: null, owner_id: 'u-qa', options: [], is_mandatory: true,
    });
    await waitFor(() => expect(send).toHaveBeenCalledWith('r1', ['q7']));
    expect(await screen.findByText('Sent Q-07 to Quinn Tester.')).toBeInTheDocument();
  });

  it('sends unsent drafts from the board without leaving it', async () => {
    signIn(me('u-ba', 'Bilal Analyst'), ['stakeholder.manage', 'requirement.edit']);
    vi.spyOn(endpoints, 'questions').mockResolvedValue([
      question('q1', 'Q-01', 'open'), question('q2', 'Q-02', 'draft'), question('q3', 'Q-03', 'draft'),
    ]);
    const plan = vi.spyOn(endpoints, 'sendPlan').mockResolvedValue({ sent: 2, recipients: 1, unassigned: [] });
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=questions');

    expect(await screen.findByText(/2 draft questions have not been sent yet/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Review first' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Send now' }));
    await waitFor(() => expect(plan).toHaveBeenCalledWith('r1', ['a1', 'a2', 'a3']));
    expect(await screen.findByText('Sent 2 questions to 1 person.')).toBeInTheDocument();
  });

  it('reviews drafts on the board: shows who each goes to, keeps unticked ones, sends the rest', async () => {
    signIn(me('u-ba', 'Bilal Analyst'), ['stakeholder.manage', 'requirement.edit']);
    vi.spyOn(endpoints, 'questions').mockResolvedValue([
      question('q1', 'Q-01', 'open'),
      question('q2', 'Q-02', 'draft', { owner_id: null, owner_name: null, suggested_role: 'qa_engineer' }),
      question('q3', 'Q-03', 'draft'),
    ]);
    const update = vi.spyOn(endpoints, 'updateQuestion').mockResolvedValue(question('q2', 'Q-02', 'draft'));
    const send = vi.spyOn(endpoints, 'sendQuestions').mockResolvedValue([]);
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=questions');

    await user.click(await screen.findByRole('button', { name: 'Review first' }));
    const dialog = await screen.findByRole('dialog', { name: 'Review drafts before sending' });
    // A draft with no person shows who its role routes it to.
    expect(await within(dialog).findByText('Picked by role: QA engineer')).toBeInTheDocument();
    expect(within(dialog).getByRole('combobox', { name: 'Person for Q-02' })).toHaveTextContent('Quinn Tester');
    expect(within(dialog).getByRole('combobox', { name: 'Person for Q-03' })).toHaveTextContent('Sam Secure');
    await user.click(within(dialog).getByRole('checkbox', { name: 'Send Q-03' }));
    await user.click(within(dialog).getByRole('button', { name: 'Send 1 question' }));
    await waitFor(() => expect(send).toHaveBeenCalledWith('r1', ['q2']));
    expect(update).toHaveBeenCalledWith('r1', 'q2', { owner_id: 'u-qa' });
    expect(await screen.findByText('Sent Q-02 to Quinn Tester.')).toBeInTheDocument();
  });

  it('hides Add question from people who cannot manage stakeholders', async () => {
    signIn(me('u-qa', 'Quinn Tester'), ['question.answer']);
    vi.spyOn(endpoints, 'questions').mockResolvedValue([question('q1', 'Q-01', 'open')]);
    renderApp('/requirements/r1?tab=questions');
    expect(await screen.findByText('Q-01')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '+ Add question' })).not.toBeInTheDocument();
  });

  describe('Generate spec on Consolidate', () => {
    const run = (status: string, extra: Partial<AgentRun> = {}): AgentRun => ({
      id: 'run1', agent_key: 'requirement_engineer', status, provider_kind: 'openai_compatible', model_id: 'gemini',
      summary: null, error: null, input_tokens: 0, output_tokens: 0, created_at: '2026-12-19T05:00:00Z', ...extra,
    });
    const story = { id: 'i1', item_type: 'user_story', key: 'US-001', title: 'Download', body: {}, section: null,
      confirmation_state: 'ai_suggestion', origin: 'ai', parent_id: null, confidence: 1, confirmed_by_name: null,
      created_by: 'u-ba', sources: [] } as Item;
    beforeEach(() => {
      signIn(me('u-ba', 'Bilal Analyst'), ['stakeholder.manage', 'requirement.edit', 'requirement.analyze']);
      // The requirement reloads at the stage the move took it to.
      let stage = 'consolidation';
      vi.spyOn(endpoints, 'requirement').mockImplementation(() => Promise.resolve({ ...REQ, stage }));
      vi.spyOn(endpoints, 'questions').mockResolvedValue([question('q1', 'Q-01', 'confirmed')]);
      vi.spyOn(endpoints, 'conflicts').mockResolvedValue([]);
      vi.spyOn(endpoints, 'decisions').mockResolvedValue([]);
      vi.spyOn(endpoints, 'quality').mockResolvedValue([]);
      vi.spyOn(endpoints, 'agentRuns').mockResolvedValue([]);
      vi.spyOn(endpoints, 'move').mockImplementation(() => {
        stage = 'generation';
        return Promise.resolve({ stage, status: 'draft' });
      });
    });

    it('stays on Consolidate with a loader until the AI has written the spec, then opens Generate', async () => {
      vi.spyOn(endpoints, 'items').mockResolvedValue([]);
      const start = vi.spyOn(endpoints, 'runAgent').mockResolvedValue(run('queued'));
      vi.spyOn(endpoints, 'agentRun').mockResolvedValue(run('succeeded'));
      const user = userEvent.setup();
      renderApp('/requirements/r1?tab=consolidate');

      await user.click(await screen.findByRole('button', { name: 'Generate spec' }));
      expect(await screen.findByRole('progressbar', { name: 'AI is writing the specification' })).toBeInTheDocument();
      expect(start).toHaveBeenCalledWith('r1', 'requirement_engineer');
      expect(await screen.findByRole('tab', { name: /User stories/ }, { timeout: 4000 })).toBeInTheDocument();
    });

    it('shows why when the AI fails, and stays on Consolidate', async () => {
      vi.spyOn(endpoints, 'items').mockResolvedValue([]);
      vi.spyOn(endpoints, 'runAgent').mockResolvedValue(run('failed', { error: 'The AI provider returned an error (503)' }));
      const user = userEvent.setup();
      renderApp('/requirements/r1?tab=consolidate');

      await user.click(await screen.findByRole('button', { name: 'Generate spec' }));
      expect(await screen.findByText(/Generating the specification failed: The AI provider returned an error \(503\)/)).toBeInTheDocument();
      expect(screen.getByRole('button', { name: 'Try again' })).toBeEnabled();
    });

    describe('Answer check', () => {
      const warning = (id: string, extra: Partial<Conflict>): Conflict => ({
        id, kind: 'conflict', title: 'How far back?', description: 'Both cannot be true.', positions: [], question_ids: ['q1', 'q2'],
        status: 'open', origin: 'ai', decision_id: null, suggested_question: null, follow_up_question_id: null,
        resolution_note: null, created_at: '2026-12-20T10:00:00Z', ...extra,
      });
      const clash = warning('c1', { positions: [
        { user_id: 'u-sec', position: '7 years', question_key: 'Q-01' },
        { user_id: 'u-sec', position: '3 years', question_key: 'Q-02' },
      ] });
      const vague = warning('c2', { kind: 'undecided', title: 'No limit set', question_ids: ['q1'], suggested_question: 'What is the limit?' });
      beforeEach(() => {
        signIn(me('u-ba', 'Bilal Analyst'), ['stakeholder.manage', 'requirement.edit', 'requirement.analyze', 'decision.record']);
        vi.spyOn(endpoints, 'items').mockResolvedValue([]);
        vi.spyOn(endpoints, 'members').mockResolvedValue(MEMBERS);
      });

      it('checks the answers with a loader, then shows what it found', async () => {
        const start = vi.spyOn(endpoints, 'runAgent').mockResolvedValue(run('queued'));
        vi.spyOn(endpoints, 'agentRun').mockImplementation(() => {
          vi.spyOn(endpoints, 'conflicts').mockResolvedValue([clash]);
          vi.spyOn(endpoints, 'agentRuns').mockResolvedValue([run('succeeded', { agent_key: 'answer_checker' })]);
          return Promise.resolve(run('succeeded'));
        });
        const user = userEvent.setup();
        renderApp('/requirements/r1?tab=consolidate');
        await user.click(await screen.findByRole('button', { name: 'Check answers' }));
        expect(await screen.findByRole('progressbar', { name: 'AI is checking the answers' })).toBeInTheDocument();
        expect(start).toHaveBeenCalledWith('r1', 'answer_checker');
        expect(await screen.findByText('Answer check · 1 to review', {}, { timeout: 4000 })).toBeInTheDocument();
        expect(screen.getByRole('button', { name: 'Check again' })).toBeEnabled();
        // A warning does not stop the spec.
        expect(screen.getByRole('button', { name: 'Generate spec' })).toBeEnabled();
      });

      it('records a decision that neither answer gave', async () => {
        vi.spyOn(endpoints, 'conflicts').mockResolvedValue([clash]);
        const decide = vi.spyOn(endpoints, 'recordDecision').mockResolvedValue({} as never);
        const user = userEvent.setup();
        renderApp('/requirements/r1?tab=consolidate');
        expect(await screen.findByRole('radio', { name: 'Use Q-01 · Sam Secure' })).toBeInTheDocument();
        await user.click(screen.getByRole('radio', { name: 'Decide something else' }));
        await user.type(screen.getByLabelText('Rationale (kept in the decision log)'), 'Cost');
        expect(screen.getByRole('button', { name: 'Record decision' })).toBeDisabled();
        await user.type(screen.getByLabelText('Decision'), '5 years');
        await user.click(screen.getByRole('button', { name: 'Record decision' }));
        expect(decide).toHaveBeenCalledWith('r1', expect.objectContaining({ decision: '5 years', conflict_id: 'c1' }));
      });

      it('sends a follow-up to the person who answered, or dismisses with a reason', async () => {
        vi.spyOn(endpoints, 'conflicts').mockResolvedValue([vague]);
        const ask = vi.spyOn(endpoints, 'askFollowUp').mockResolvedValue(vague);
        const dismiss = vi.spyOn(endpoints, 'dismissConflict').mockResolvedValue(vague);
        const user = userEvent.setup();
        renderApp('/requirements/r1?tab=consolidate');
        await user.click(await screen.findByRole('button', { name: 'Send question' }));
        expect(ask).toHaveBeenCalledWith('r1', 'c2', { text: 'What is the limit?', owner_id: 'u-sec' });
        await user.click(await screen.findByRole('button', { name: 'Dismiss' }));
        expect(screen.getByRole('button', { name: 'Dismiss with this reason' })).toBeDisabled();
        await user.type(screen.getByLabelText('Why does this not matter?'), 'False alarm');
        await user.click(screen.getByRole('button', { name: 'Dismiss with this reason' }));
        expect(dismiss).toHaveBeenCalledWith('r1', 'c2', 'False alarm');
      });

      it('waits until every question is confirmed', async () => {
        vi.spyOn(endpoints, 'questions').mockResolvedValue([question('q1', 'Q-01', 'confirmed'), question('q2', 'Q-02', 'open')]);
        renderApp('/requirements/r1?tab=consolidate');
        expect(await screen.findByRole('button', { name: 'Check answers' })).toBeDisabled();
        expect(screen.getByText(/once every question is confirmed \(1 left\)/)).toBeInTheDocument();
      });
    });

    it('opens an existing spec without asking the AI again', async () => {
      vi.spyOn(endpoints, 'items').mockResolvedValue([story]);
      const start = vi.spyOn(endpoints, 'runAgent');
      const user = userEvent.setup();
      renderApp('/requirements/r1?tab=consolidate');

      await user.click(await screen.findByRole('button', { name: 'Open specification' }));
      expect(await screen.findByRole('tab', { name: 'User stories' })).toBeInTheDocument();
      expect(start).not.toHaveBeenCalled();
    });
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

  it('opens the question itself from its notification, as it is now, even when it is already open', async () => {
    signIn(me('u-ba', 'Bilal Analyst'), ['stakeholder.manage']); // Bilal owns the requirement
    let status = 'open';
    vi.spyOn(endpoints, 'questions').mockImplementation(() => Promise.resolve([
      question('q1', 'Q-01', 'open'),
      question('q2', 'Q-02', status, status === 'open' ? {} : {
        answers: [{ id: 'a1', author_name: 'Sam Secure', body: 'Above SAR 50,000.', is_accepted: false, created_at: '2026-12-16T10:00:00Z' }],
      }),
    ]));
    vi.spyOn(endpoints, 'comments').mockResolvedValue([]);
    vi.spyOn(endpoints, 'readNotification').mockResolvedValue(undefined as never);
    vi.spyOn(endpoints, 'notifications').mockResolvedValue({
      items: [{ id: 'n1', title: 'CBP-REQ-008 Q-02 is ready for review', body: null, link: '/requirements/r1?tab=questions&q=q2', read_at: null, created_at: '2026-12-16T10:00:00Z' }],
      total: 1, unread: 1, limit: 20, offset: 0,
    });
    const user = userEvent.setup();
    const { router } = renderApp('/requirements/r1?tab=questions&q=q2');
    expect(await screen.findByText(/Question Q-02\?/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Draft final answer with AI' })).not.toBeInTheDocument();

    status = 'answered'; // Sam sends it for review while the page is open.
    await user.click(await screen.findByRole('button', { name: 'Notifications, 1 unread' }));
    await user.click(await screen.findByRole('button', { name: /Q-02 is ready for review/ }));
    expect(router.state.location.search).toBe('?tab=questions&q=q2');
    expect(await screen.findByRole('button', { name: 'Draft final answer with AI' })).toBeInTheDocument();
  });

  it('lets the requirement owner ask the AI for a draft of a question sent for review', async () => {
    signIn(me('u-ba', 'Bilal Analyst'), ['stakeholder.manage']); // Bilal owns the requirement
    vi.spyOn(endpoints, 'questions').mockResolvedValue([question('q2', 'Q-02', 'answered', {
      answers: [{ id: 'a1', author_name: 'Sam Secure', body: 'Above SAR 50,000.', is_accepted: false, created_at: '2026-12-16T10:00:00Z' }],
    })]);
    vi.spyOn(endpoints, 'comments').mockResolvedValue([]);
    let finish: (v: never) => void = () => undefined;
    const draft = vi.spyOn(endpoints, 'draftFinalAnswer').mockReturnValue(new Promise((done) => { finish = done; }));
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=discovery&q=q2');

    expect(await screen.findByText('Drafted by AI, sent by a person')).toBeInTheDocument();
    // No writing it yourself and no per-answer confirm: one button asks the AI.
    expect(screen.queryByRole('textbox', { name: 'AI draft' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Confirm answer' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Reopen for Sam Secure' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Draft final answer with AI' }));
    expect(draft).toHaveBeenCalledWith('r1', 'q2');
    // A loader shows while the AI works.
    expect(screen.getByRole('progressbar', { name: 'AI is drafting the final answer' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Drafting…' })).toBeDisabled();
    finish({} as never);
    await waitFor(() => expect(screen.queryByRole('progressbar', { name: 'AI is drafting the final answer' })).not.toBeInTheDocument());
  });

  it('lets the requirement owner edit the AI draft and confirm the question', async () => {
    signIn(me('u-ba', 'Bilal Analyst'), ['stakeholder.manage']);
    vi.spyOn(endpoints, 'questions').mockResolvedValue([question('q2', 'Q-02', 'answered', {
      answers: [{ id: 'a1', author_name: 'Sam Secure', body: 'Above SAR 50,000.', is_accepted: false, created_at: '2026-12-16T10:00:00Z' }],
      final_draft: 'A second approver above SAR 50,000.', final_draft_open_points: ['Is the limit per day or per payment?'],
      final_draft_contradictions: [], final_draft_model: 'gemini-3.5-flash-lite', final_draft_at: '2026-12-18T10:00:00Z',
    })]);
    vi.spyOn(endpoints, 'comments').mockResolvedValue([]);
    const confirm = vi.spyOn(endpoints, 'confirmQuestion').mockResolvedValue({} as never);
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=discovery&q=q2');

    expect(await screen.findByText('Is the limit per day or per payment?')).toBeInTheDocument();
    const box = screen.getByRole('textbox', { name: 'AI draft' });
    expect(box).toHaveValue('A second approver above SAR 50,000.');
    expect(screen.getByRole('button', { name: 'Draft again with AI' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Reopen for Sam Secure' })).toBeInTheDocument();
    await user.clear(box);
    await user.type(box, 'A second approver above SAR 50,000 per payment.');
    await user.click(screen.getByRole('button', { name: 'Confirm question' }));
    expect(confirm).toHaveBeenCalledWith('r1', 'q2', 'A second approver above SAR 50,000 per payment.');
  });

  it('asks the requirement owner why when reopening a question for the assignee', async () => {
    signIn(me('u-ba', 'Bilal Analyst'), ['stakeholder.manage']);
    vi.spyOn(endpoints, 'questions').mockResolvedValue([question('q2', 'Q-02', 'answered', {
      answers: [{ id: 'a1', author_name: 'Sam Secure', body: 'Above SAR 50,000.', is_accepted: false, created_at: '2026-12-16T10:00:00Z' }],
      final_draft: 'A second approver above SAR 50,000.', final_draft_model: 'gemini-3.5-flash-lite',
    })]);
    vi.spyOn(endpoints, 'comments').mockResolvedValue([]);
    const reopen = vi.spyOn(endpoints, 'reopenQuestion').mockResolvedValue({} as never);
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=discovery&q=q2');

    await user.click(await screen.findByRole('button', { name: 'Reopen for Sam Secure' }));
    const send = screen.getByRole('button', { name: 'Reopen' });
    expect(send).toBeDisabled();
    await user.type(screen.getByRole('textbox', { name: 'Why reopen?' }), 'Per payment or per day?');
    await user.click(send);
    expect(reopen).toHaveBeenCalledWith('r1', 'q2', 'Per payment or per day?');
  });

  it('lets the assignee ask the AI for a draft answer and makes them fill in its gaps', async () => {
    signIn(me('u-sec', 'Sam Secure'), ['question.answer']);
    vi.spyOn(endpoints, 'questions').mockResolvedValue([question('q1', 'Q-01', 'open')]);
    vi.spyOn(endpoints, 'comments').mockResolvedValue([]);
    const assist = vi.spyOn(endpoints, 'assistAnswer').mockResolvedValue({
      answer: 'A second approver is needed above [confirm: limit in SAR].',
      needs_your_input: ['limit in SAR'], provider_kind: 'openai_compatible', model_id: 'gemini-3.5-flash-lite',
    });
    const answer = vi.spyOn(endpoints, 'answer').mockResolvedValue({} as never);
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=discovery&q=q1');

    const box = await screen.findByRole('textbox', { name: 'Answer' });
    await user.type(box, 'second approver');
    await user.click(screen.getByRole('button', { name: 'Help me write with AI' }));
    expect(assist).toHaveBeenCalledWith('r1', 'q1', 'second approver');
    expect(await screen.findByText('[confirm: limit in SAR]')).toBeInTheDocument();
    // A gap left means it cannot be submitted yet.
    expect(screen.getByRole('button', { name: 'Submit answer' })).toBeDisabled();
    await user.clear(box);
    await user.type(box, 'A second approver is needed above SAR 50,000.');
    await user.click(screen.getByRole('button', { name: 'Submit answer' }));
    expect(answer).toHaveBeenCalledWith('r1', 'q1', 'A second approver is needed above SAR 50,000.', '', true);
  });

  it('highlights why a question was sent back, with earlier reopens below', async () => {
    signIn(me('u-sec', 'Sam Secure'), ['question.answer']);
    vi.spyOn(endpoints, 'questions').mockResolvedValue([question('q1', 'Q-01', 'open', {
      reopens: [
        { reason: 'Per payment or per day?', from_status: 'answered', by_name: 'Bilal Analyst', created_at: '2026-12-18T12:00:00Z' },
        { reason: 'Which currency?', from_status: 'confirmed', by_name: 'Bilal Analyst', created_at: '2026-12-17T12:00:00Z' },
      ],
    })]);
    vi.spyOn(endpoints, 'comments').mockResolvedValue([]);
    renderApp('/requirements/r1?tab=discovery&q=q1');

    const latest = await screen.findByRole('alert', { name: 'Latest reopen' });
    expect(within(latest).getByText(/Sent back to you by Bilal Analyst from review/)).toBeInTheDocument();
    expect(within(latest).getByText('Per payment or per day?')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Reopen history · 2' })).toBeInTheDocument();
    expect(screen.getByText('Which currency?')).toBeInTheDocument();
    expect(screen.getByText('No comments yet.')).toBeInTheDocument();
  });

  it('lets the reviewer who raised a question confirm it, not the requirement owner', async () => {
    const raised = question('q4', 'Q-04', 'answered', {
      answers: [{ id: 'a1', author_name: 'Sam Secure', body: 'Lock after 5 tries.', is_accepted: false, created_at: '2026-12-16T10:00:00Z' }],
      final_draft: 'Lock the account after 5 failed sign-ins.', final_draft_model: 'gemini-3.5-flash-lite',
      confirmer_id: 'u-qa', confirmer_name: 'Quinn Tester', raised_in_review: true,
    });
    vi.spyOn(endpoints, 'questions').mockResolvedValue([raised]);
    vi.spyOn(endpoints, 'comments').mockResolvedValue([]);
    signIn(me('u-qa', 'Quinn Tester'), ['question.answer']);
    const view = renderApp('/requirements/r1?tab=discovery&q=q4');

    expect(await screen.findByText('Raised in review')).toBeInTheDocument();
    expect(screen.getByText('Quinn Tester (raised it in review)')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Confirm question' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Reopen for Sam Secure' })).toBeInTheDocument();
    view.unmount();

    // Bilal owns the requirement: here he adds input, but Quinn confirms.
    signIn(me('u-ba', 'Bilal Analyst'), ['stakeholder.manage']);
    renderApp('/requirements/r1?tab=discovery&q=q4');
    expect(await screen.findByRole('button', { name: 'Save my input' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Confirm question' })).not.toBeInTheDocument();
  });

  it('lets other reviewers add their input to the draft but not draft, reopen or confirm', async () => {
    signIn(me('u-pm', 'Priya Manager'), ['stakeholder.manage']);
    vi.spyOn(endpoints, 'questions').mockResolvedValue([question('q2', 'Q-02', 'answered', {
      answers: [{ id: 'a1', author_name: 'Sam Secure', body: 'Above SAR 50,000.', is_accepted: false, created_at: '2026-12-16T10:00:00Z' }],
      final_draft: 'A second approver above SAR 50,000.', final_draft_model: 'gemini-3.5-flash-lite',
    })]);
    vi.spyOn(endpoints, 'comments').mockResolvedValue([]);
    const save = vi.spyOn(endpoints, 'editFinalDraft').mockResolvedValue({} as never);
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=discovery&q=q2');

    const box = await screen.findByRole('textbox', { name: 'AI draft' });
    for (const name of ['Confirm question', 'Draft again with AI', 'Reopen for Sam Secure']) {
      expect(screen.queryByRole('button', { name })).not.toBeInTheDocument();
    }
    await user.type(box, ' Weekends included.');
    await user.click(screen.getByRole('button', { name: 'Save my input' }));
    expect(save).toHaveBeenCalledWith('r1', 'q2', 'A second approver above SAR 50,000. Weekends included.');
  });

  it('lets the assignee send their answers for review', async () => {
    signIn(me('u-sec', 'Sam Secure'), ['question.answer']);
    vi.spyOn(endpoints, 'questions').mockResolvedValue([question('q1', 'Q-01', 'open', {
      answers: [{ id: 'a1', author_name: 'Sam Secure', body: 'Above SAR 50,000.', is_accepted: false, created_at: '2026-12-16T10:00:00Z' }],
    })]);
    vi.spyOn(endpoints, 'comments').mockResolvedValue([]);
    const send = vi.spyOn(endpoints, 'sendQuestionForReview').mockResolvedValue({} as never);
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=discovery&q=q1');

    // They can still add more before sending.
    expect(await screen.findByRole('button', { name: 'Submit answer' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Send for review' }));
    expect(send).toHaveBeenCalledWith('r1', 'q1');
  });

  it('asks before a test answer is submitted, and lets the person go back or continue', async () => {
    signIn(me('u-sec', 'Sam Secure'), ['question.answer']);
    vi.spyOn(endpoints, 'questions').mockResolvedValue([question('q1', 'Q-01', 'open')]);
    vi.spyOn(endpoints, 'comments').mockResolvedValue([]);
    const answer = vi.spyOn(endpoints, 'answer').mockResolvedValue({} as never);
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=discovery&q=q1');

    await user.type(await screen.findByRole('textbox', { name: 'Answer' }), 'tesfasdfds');
    await user.click(screen.getByRole('button', { name: 'Submit answer' }));
    await user.click(within(await screen.findByRole('dialog', { name: 'Is this the real answer?' })).getByRole('button', { name: 'Go back and edit' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(answer).not.toHaveBeenCalled();
    await user.click(screen.getByRole('button', { name: 'Submit answer' }));
    await user.click(await screen.findByRole('button', { name: 'Submit anyway' }));
    expect(answer).toHaveBeenCalledWith('r1', 'q1', 'tesfasdfds', '', false);
  });

  it('asks before a test answer is confirmed, and lets the reviewer continue', async () => {
    signIn(me('u-ba', 'Bilal Analyst'), ['stakeholder.manage']);
    vi.spyOn(endpoints, 'questions').mockResolvedValue([question('q2', 'Q-02', 'answered', {
      final_draft: 'test', final_draft_open_points: [], final_draft_contradictions: [], final_draft_at: '2026-12-18T10:00:00Z',
    })]);
    vi.spyOn(endpoints, 'comments').mockResolvedValue([]);
    const confirm = vi.spyOn(endpoints, 'confirmQuestion').mockResolvedValue({} as never);
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=discovery&q=q2');

    await user.click(await screen.findByRole('button', { name: 'Confirm question' }));
    expect(confirm).not.toHaveBeenCalled();
    await user.click(await screen.findByRole('button', { name: 'Confirm anyway' }));
    expect(confirm).toHaveBeenCalledWith('r1', 'q2', 'test');
  });

  it('lets the requirement owner save their own answer as final, with no review', async () => {
    signIn(me('u-ba', 'Bilal Analyst'), ['question.answer']);
    vi.spyOn(endpoints, 'questions').mockResolvedValue([question('q1', 'Q-01', 'open', {
      owner_id: 'u-ba', owner_name: 'Bilal Analyst', confirmer_id: 'u-ba', confirmer_name: 'Bilal Analyst',
    })]);
    vi.spyOn(endpoints, 'comments').mockResolvedValue([]);
    const final = vi.spyOn(endpoints, 'answerAsFinal').mockResolvedValue({} as never);
    const answer = vi.spyOn(endpoints, 'answer');
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=discovery&q=q1');

    await user.type(await screen.findByRole('textbox', { name: 'Answer' }), 'SAR 50,000 a day.');
    expect(screen.queryByRole('button', { name: 'Send for review' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Submit answer' })).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Save as final answer' }));
    expect(final).toHaveBeenCalledWith('r1', 'q1', 'SAR 50,000 a day.', '', false);
    expect(answer).not.toHaveBeenCalled();
  });

  it('keeps the review step when someone else confirms the owner\'s answer', async () => {
    signIn(me('u-ba', 'Bilal Analyst'), ['question.answer']);
    vi.spyOn(endpoints, 'questions').mockResolvedValue([question('q1', 'Q-01', 'open', {
      owner_id: 'u-ba', owner_name: 'Bilal Analyst', confirmer_id: 'u-pm', confirmer_name: 'Paula Manager',
    })]);
    vi.spyOn(endpoints, 'comments').mockResolvedValue([]);
    renderApp('/requirements/r1?tab=discovery&q=q1');

    expect(await screen.findByRole('button', { name: 'Submit answer' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Send for review' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Save as final answer' })).not.toBeInTheDocument();
  });

  it('lets any member reply to an answer', async () => {
    signIn(me('u-qa', 'Quinn Tester'), ['question.answer']);
    vi.spyOn(endpoints, 'questions').mockResolvedValue([question('q2', 'Q-02', 'answered', {
      answers: [{ id: 'a1', author_name: 'Sam Secure', body: 'Above SAR 50,000.', is_accepted: false, created_at: '2026-12-16T10:00:00Z' }],
    })]);
    vi.spyOn(endpoints, 'comments').mockResolvedValue([]);
    const add = vi.spyOn(endpoints, 'addComment').mockResolvedValue({} as never);
    const user = userEvent.setup();
    renderApp('/requirements/r1?tab=discovery&q=q2');

    await user.click(await screen.findByRole('button', { name: 'Reply' }));
    await user.type(screen.getByRole('textbox', { name: 'Reply to Sam Secure' }), 'Per day or per payment?');
    await user.click(screen.getByRole('button', { name: 'Send' }));
    expect(add).toHaveBeenCalledWith('r1', { entity_type: 'answer', entity_id: 'a1', body: 'Per day or per payment?' });
    // Not an editor: no final-answer step.
    expect(screen.queryByRole('button', { name: 'Confirm question' })).not.toBeInTheDocument();
  });

  it('does not let anyone but the assignee answer, even the analyst', async () => {
    signIn(me('u-ba', 'Bilal Analyst'), ['stakeholder.manage', 'question.answer']);
    vi.spyOn(endpoints, 'questions').mockResolvedValue([question('q1', 'Q-01', 'open')]);
    renderApp('/requirements/r1?tab=discovery&q=q1');

    expect(await screen.findByText(/Only Sam Secure can answer this question/)).toBeInTheDocument();
    expect(screen.getByText(/or reassign the question to someone else/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Submit answer' })).not.toBeInTheDocument();
    // Bilal owns the requirement, so he may hand the question to someone else.
    expect(screen.getByRole('button', { name: 'Reassign' })).toBeInTheDocument();
  });

  it('lets only the requirement owner reassign a sent question', async () => {
    signIn(me('u-pm', 'Priya Manager'), ['stakeholder.manage', 'question.answer']);
    vi.spyOn(endpoints, 'questions').mockResolvedValue([question('q1', 'Q-01', 'open')]);
    renderApp('/requirements/r1?tab=discovery&q=q1');

    expect(await screen.findByText(/Only Sam Secure can answer this question/)).toBeInTheDocument();
    expect(screen.queryByText(/or reassign the question/)).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Reassign' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Give 3 more days' })).not.toBeInTheDocument();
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
    expect(answer).toHaveBeenCalledWith('r1', 'q1', 'Per the card policy.', 'SAR 50,000', false);
    expect(screen.queryByRole('button', { name: 'Reassign' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Attach evidence' })).toBeDisabled();
  }, 15000);
});
