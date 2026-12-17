import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { BackendStatusCard } from '../features/system/BackendStatusCard';
import { ApiError } from '../shared/api/errors';
import * as system from '../shared/api/system';

vi.mock('../shared/api/system');

const meta: system.ServiceMeta = {
  service: 'platform-api',
  version: '0.1.0',
  environment: 'local',
  api_version: 'v1',
};

describe('BackendStatusCard', () => {
  beforeEach(() => vi.resetAllMocks());

  it('shows connected when the API and database are ready', async () => {
    vi.mocked(system.getReady).mockResolvedValue({ status: 'ok', checks: { database: 'ok' } });
    vi.mocked(system.getMeta).mockResolvedValue(meta);
    render(<BackendStatusCard />);
    expect(await screen.findByText('Connected')).toBeInTheDocument();
    expect(screen.getByText(/platform-api v0.1.0/)).toBeInTheDocument();
  });

  it('shows degraded when the database is down', async () => {
    vi.mocked(system.getReady).mockResolvedValue({ status: 'degraded', checks: { database: 'failed' } });
    vi.mocked(system.getMeta).mockResolvedValue(meta);
    render(<BackendStatusCard />);
    expect(await screen.findByText('Degraded')).toBeInTheDocument();
  });

  it('shows unavailable when the API cannot be reached', async () => {
    vi.mocked(system.getReady).mockRejectedValue(
      new ApiError(0, 'network_error', 'The server could not be reached.', null, null),
    );
    vi.mocked(system.getMeta).mockResolvedValue(meta);
    render(<BackendStatusCard />);
    expect(await screen.findByText('Unavailable')).toBeInTheDocument();
    expect(screen.getByText('The server could not be reached.')).toBeInTheDocument();
  });
});
