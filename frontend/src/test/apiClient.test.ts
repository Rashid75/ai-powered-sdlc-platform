import { AxiosError, AxiosHeaders } from 'axios';
import { describe, expect, it } from 'vitest';

import { toApiError } from '../shared/api/client';
import { ApiError, describeError } from '../shared/api/errors';

function axiosErrorWith(status: number, data: unknown): AxiosError {
  const headers = new AxiosHeaders();
  return new AxiosError('fail', 'ERR', { headers }, null, {
    status,
    statusText: '',
    headers: {},
    config: { headers },
    data,
  });
}

describe('toApiError', () => {
  it('maps the backend error envelope', () => {
    const err = toApiError(
      axiosErrorWith(404, {
        error: { code: 'not_found', message: 'Requirement not found', details: null, request_id: 'abc12345' },
      }),
    );
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(404);
    expect(err.code).toBe('not_found');
    expect(describeError(err)).toBe('Requirement not found (reference abc12345)');
  });

  it('handles responses that are not the envelope', () => {
    const err = toApiError(axiosErrorWith(502, '<html>bad gateway</html>'));
    expect(err.code).toBe('http_error');
    expect(err.status).toBe(502);
  });

  it('reports network failures with status 0', () => {
    const err = toApiError(new AxiosError('Network Error', 'ERR_NETWORK'));
    expect(err.status).toBe(0);
    expect(err.code).toBe('network_error');
  });
});
