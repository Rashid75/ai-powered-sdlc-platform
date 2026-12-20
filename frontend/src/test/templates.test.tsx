import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { endpoints } from '../shared/api/endpoints';
import type { Template } from '../shared/api/types';
import { renderApp } from './renderApp';

const template = (code: string, name: string, extra: Partial<Template> = {}): Template => ({
  id: code, code, version: 2, name, description: null, requirement_type: code, is_active: true,
  mandatory_sections: [{ key: 'limits', title: 'Limits', description: 'Daily and per-role limits.' }],
  mandatory_stakeholder_roles: ['product_owner', 'security'], approval_roles: ['security'],
  question_bank: [], min_quality_score: 70,
  ai_authority: { auto_stage_transition: false, draft_questions: true }, ...extra,
});

describe('Templates & policies', () => {
  beforeEach(() => {
    window.sessionStorage.setItem('ai-sdlc.dev-user', 'ba@example.test');
    vi.mocked(endpoints.me).mockResolvedValue({
      user: { id: 'u1', email: 'ba@example.test', display_name: 'Bilal Analyst', job_title: null, global_roles: [] },
      permissions: [], memberships: [], mfa_verified: false, auth_method: 'dev',
    });
    vi.spyOn(endpoints, 'templates').mockResolvedValue([
      template('bug_fix', 'Bug fix'),
      template('payment_workflow', 'Payment workflow', {
        question_bank: [
          { key: 'q1', text: 'What are the daily limits?', mandatory: true, section: 'limits', suggested_role: 'product_owner' },
          { key: 'q2', text: 'How are holidays handled?', mandatory: false, options: ['Skip', 'Next day'] },
        ],
      }),
    ]);
  });

  it('shows the first template: who takes part, who signs off and what AI may do', async () => {
    renderApp('/templates');

    expect(await screen.findByRole('heading', { level: 2, name: 'Bug fix' })).toBeInTheDocument();
    const people = screen.getByRole('table', { name: 'Who is involved' });
    expect(within(people).getAllByTitle('Must take part')).toHaveLength(2);
    expect(within(within(people).getByRole('row', { name: /Security/ })).getByTitle('Must sign off')).toBeInTheDocument();
    const ai = within(screen.getByRole('list', { name: 'What AI may do' })).getAllByRole('listitem');
    expect(ai.map((li) => li.textContent)).toEqual([
      'Draft clarification questionsAllowed', 'Move a requirement to the next stageNot allowed',
    ]);
    expect(screen.getByText('This template has no standard questions.')).toBeInTheDocument();
  });

  it('opens the template in the link and switches type', async () => {
    const user = userEvent.setup();
    const { router } = renderApp('/templates?template=payment_workflow');

    const questions = within(await screen.findByRole('list', { name: 'Standard questions' })).getAllByRole('listitem');
    expect(questions[0]).toHaveTextContent('Limits · Usually answered by: Product owner');
    expect(questions[0]).toHaveTextContent('Mandatory');
    expect(questions[1]).toHaveTextContent('Choices: Skip, Next day');
    expect(questions[1]).toHaveTextContent('Optional');

    const types = within(screen.getByRole('navigation', { name: 'Requirement types' }));
    expect(types.getByRole('button', { name: /Payment workflow/ })).toHaveAttribute('aria-current', 'true');
    await user.click(types.getByRole('button', { name: /Bug fix/ }));
    expect(await screen.findByRole('heading', { level: 2, name: 'Bug fix' })).toBeInTheDocument();
    expect(router.state.location.search).toBe('?template=bug_fix');
  });
});
