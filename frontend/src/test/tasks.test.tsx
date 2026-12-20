import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { endpoints } from '../shared/api/endpoints';
import type { Task } from '../shared/api/types';
import { dueLabel, timeAgo } from '../shared/ui/dates';
import { renderApp } from './renderApp';

const inDays = (n: number) => {
  const d = new Date();
  d.setDate(d.getDate() + n);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
};
const task = (kind: string, title: string, due: string | null = null): Task => ({
  kind, title, requirement_id: 'r1', requirement_key: 'REQ-003', requirement_title: 'Card limits',
  link: '/requirements/r1?tab=items', due_date: due,
});

function load(tasks: Task[]) {
  vi.spyOn(endpoints, 'tasks').mockResolvedValue({ total: tasks.length, items: tasks });
  vi.spyOn(endpoints, 'notifications').mockResolvedValue({ items: [], total: 0, limit: 20, offset: 0, unread: 0 });
}

describe('My tasks', () => {
  beforeEach(() => {
    window.sessionStorage.setItem('ai-sdlc.dev-user', 'ba@example.test');
    vi.mocked(endpoints.me).mockResolvedValue({
      user: { id: 'u1', email: 'ba@example.test', display_name: 'Bilal Analyst', job_title: null, global_roles: [] },
      permissions: [], memberships: [], mfa_verified: false, auth_method: 'dev',
    });
  });

  it('groups tasks by urgency, names the requirement and filters by type', async () => {
    load([
      task('confirm_items', 'REQ-003: 12 items awaiting confirmation'),
      task('answer_question', 'Q-02: Who approves?', inDays(3)),
      task('answer_question', 'Q-01: What is the limit?', inDays(-2)),
    ]);
    const user = userEvent.setup();
    renderApp('/tasks');

    expect(await screen.findByText('3 open, 1 overdue')).toBeInTheDocument();
    expect(screen.getAllByRole('heading', { level: 3 }).map((h) => h.textContent))
      .toEqual(['Overdue (1)', 'Due in the next 7 days (1)', 'No due date (1)']);
    expect(within(screen.getByRole('list', { name: 'Overdue tasks' })).getByText('Overdue by 2 days')).toBeInTheDocument();
    const confirm = screen.getByRole('link', { name: /^12 items awaiting confirmation/ });
    expect(confirm).toHaveAttribute('href', '/requirements/r1?tab=items');
    expect(confirm).toHaveTextContent('REQ-003 · Card limits');

    await user.click(screen.getByRole('button', { name: 'Questions (2)' }));
    expect(screen.getByRole('button', { name: 'Questions (2)' })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.queryByText('12 items awaiting confirmation')).not.toBeInTheDocument();
    expect(screen.getByText('Q-02: Who approves?')).toBeInTheDocument();
  });

  it('says so when nothing is waiting', async () => {
    load([]);
    renderApp('/tasks');

    expect(await screen.findByText('Nothing needs your attention')).toBeInTheDocument();
    expect(within(screen.getByRole('main')).queryByText(/notification/i)).not.toBeInTheDocument();
    expect(screen.queryByRole('group', { name: 'Filter tasks' })).not.toBeInTheDocument();
  });
});

describe('date labels', () => {
  const now = new Date(2026, 11, 20, 9, 0);

  it('describes due dates by calendar day', () => {
    expect(dueLabel('2026-12-19', now)).toBe('Overdue by 1 day');
    expect(dueLabel('2026-12-20', now)).toBe('Due today');
    expect(dueLabel('2026-12-21', now)).toBe('Due tomorrow');
  });

  it('describes past times', () => {
    expect(timeAgo(new Date(2026, 11, 20, 8, 55).toISOString(), now)).toBe('5 min ago');
    expect(timeAgo(new Date(2026, 11, 20, 6, 0).toISOString(), now)).toBe('3 h ago');
    expect(timeAgo(new Date(2026, 11, 19, 23, 0).toISOString(), now)).toBe('Yesterday');
  });
});
