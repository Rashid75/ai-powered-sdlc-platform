import { screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { endpoints } from '../shared/api/endpoints';
import { NAVIGATION } from '../shared/navigation';
import { renderApp } from './renderApp';

vi.mock('../shared/api/system', () => ({
  getReady: () => Promise.resolve({ status: 'ok', checks: { database: 'ok' } }),
  getMeta: () =>
    Promise.resolve({ service: 'platform-api', version: '0.1.0', environment: 'local', api_version: 'v1' }),
}));

/** The permanent and temporary drawers both render the sidebar; use the first. */
function getSidebar(): HTMLElement {
  const [nav] = screen.getAllByRole('navigation', { name: 'Main navigation' });
  if (!nav) throw new Error('Sidebar not rendered');
  return nav;
}

describe('Application shell', () => {
  it('renders the overview page inside the layout', () => {
    renderApp('/');

    expect(screen.getByRole('heading', { level: 1, name: /welcome to the/i })).toBeInTheDocument();
    expect(screen.getByText('AI suggests and drafts. People decide.')).toBeInTheDocument();
  });

  it('shows every navigation item in the sidebar, except admin-only ones', () => {
    renderApp('/');

    const nav = getSidebar();
    for (const section of NAVIGATION) {
      for (const item of section.items) {
        if (item.permission) expect(within(nav).queryByText(item.label)).not.toBeInTheDocument();
        else expect(within(nav).getByText(item.label)).toBeInTheDocument();
      }
    }
  });

  it('shows AI providers to an administrator', async () => {
    window.sessionStorage.setItem('ai-sdlc.dev-user', 'admin@example.test');
    vi.mocked(endpoints.me).mockResolvedValue({
      user: { id: 'u-admin', email: 'admin@example.test', display_name: 'Alex Admin', job_title: null, global_roles: ['administrator'] },
      permissions: ['ai.configure'], memberships: [], mfa_verified: false, auth_method: 'dev',
    });
    renderApp('/');
    expect(await within(getSidebar()).findByRole('link', { name: /AI providers/ })).toHaveAttribute('href', '/admin/ai');
  });

  it('links enabled items and marks the current page as active', () => {
    renderApp('/');

    const nav = getSidebar();
    const overview = within(nav).getByRole('link', { name: /overview/i });
    expect(overview).toHaveAttribute('href', '/');
    expect(overview).toHaveClass('active');
  });

  it('disables future items and names the phase that delivers them', () => {
    renderApp('/');

    const nav = getSidebar();
    const architecture = within(nav).getByRole('button', {
      name: 'Architecture — available in Stage 8',
    });
    expect(architecture).toHaveAttribute('aria-disabled', 'true');
    expect(within(nav).queryByRole('link', { name: /architecture/i })).not.toBeInTheDocument();
    expect(within(nav).getByRole('link', { name: /projects/i })).toHaveAttribute('href', '/projects');
  });

  it('shows the current page title in the top bar', () => {
    renderApp('/');

    expect(screen.getByRole('banner')).toHaveTextContent('Overview');
  });
});
