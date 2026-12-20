import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { endpoints } from '../shared/api/endpoints';
import type { Notification } from '../shared/api/types';
import { renderApp } from './renderApp';

const note = (n: number, extra: Partial<Notification> = {}): Notification => ({
  id: String(n), title: `Note ${n}`, body: null, link: null, read_at: null, created_at: '2026-01-05T09:00:00Z', ...extra,
});

describe('Notifications screen', () => {
  let notes: Notification[];
  beforeEach(() => {
    notes = Array.from({ length: 30 }, (_, i) => note(i + 1, i >= 2 ? { read_at: '2026-01-06T09:00:00Z' } : {}));
    window.sessionStorage.setItem('ai-sdlc.dev-user', 'ba@example.test');
    vi.mocked(endpoints.me).mockResolvedValue({
      user: { id: 'u1', email: 'ba@example.test', display_name: 'Bilal Analyst', job_title: null, global_roles: [] },
      permissions: [], memberships: [], mfa_verified: false, auth_method: 'dev',
    });
    vi.spyOn(endpoints, 'tasks').mockResolvedValue({ total: 0, items: [] });
    vi.spyOn(endpoints, 'notifications').mockImplementation(({ limit = 20, offset = 0, unread_only = false } = {}) => {
      const rows = notes.filter((n) => !unread_only || !n.read_at);
      return Promise.resolve({
        items: rows.slice(offset, offset + limit), total: rows.length, limit, offset, unread: notes.filter((n) => !n.read_at).length,
      });
    });
  });

  it('opens from the bell', async () => {
    const user = userEvent.setup();
    const { router } = renderApp('/tasks');

    await user.click(await screen.findByRole('button', { name: 'Notifications, 2 unread' }));
    await user.click(await screen.findByRole('link', { name: 'See all notifications' }));
    expect(router.state.location.pathname).toBe('/notifications');
    expect(await screen.findByRole('heading', { level: 1, name: 'Notifications' })).toBeInTheDocument();
  });

  it('pages through everything, filters unread and refreshes the bell when all are read', async () => {
    const readAll = vi.spyOn(endpoints, 'readAllNotifications').mockImplementation(() => {
      notes = notes.map((n) => ({ ...n, read_at: '2026-01-07T09:00:00Z' }));
      return Promise.resolve(undefined as never);
    });
    const user = userEvent.setup();
    renderApp('/notifications');

    const main = within(await screen.findByRole('main'));
    expect(await main.findByText('Note 25')).toBeInTheDocument();
    expect(main.queryByText('Note 26')).not.toBeInTheDocument();
    await user.click(main.getByRole('button', { name: 'Go to page 2' }));
    expect(await main.findByText('Note 30')).toBeInTheDocument();

    await user.click(main.getByRole('button', { name: 'Unread' }));
    await waitFor(() => expect(main.getAllByRole('listitem')).toHaveLength(2));
    await user.click(main.getByRole('button', { name: 'Mark all read' }));
    expect(readAll).toHaveBeenCalledOnce();
    expect(await main.findByText('You have read everything.')).toBeInTheDocument();
    expect(await screen.findByRole('button', { name: 'Notifications' })).toBeInTheDocument();
  });
});
