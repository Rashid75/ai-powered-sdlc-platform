import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { renderApp } from './renderApp';

vi.mock('../shared/api/system', () => ({
  getReady: () => Promise.resolve({ status: 'ok', checks: { database: 'ok' } }),
  getMeta: () =>
    Promise.resolve({ service: 'platform-api', version: '0.1.0', environment: 'local', api_version: 'v1' }),
}));

describe('Routing', () => {
  it('shows the not-found page for an unknown URL', () => {
    renderApp('/does-not-exist');

    expect(screen.getByRole('heading', { level: 1, name: 'Page not found' })).toBeInTheDocument();
  });

  it('shows the not-found page for a feature that is not delivered yet', () => {
    renderApp('/architecture');

    expect(screen.getByRole('heading', { level: 1, name: 'Page not found' })).toBeInTheDocument();
  });

  it('navigates back to the overview from the not-found page', async () => {
    const user = userEvent.setup();
    const { router } = renderApp('/does-not-exist');

    await user.click(screen.getByRole('link', { name: 'Back to overview' }));

    expect(router.state.location.pathname).toBe('/');
    expect(screen.getByRole('heading', { level: 1, name: /welcome to the/i })).toBeInTheDocument();
  });
});
