import axios, { AxiosError, type AxiosInstance } from 'axios';

import { config } from '../../config/env';
import { ApiError, isApiErrorBody } from './errors';

/** Optional hook for adding authentication headers (set by the auth layer). */
export type HeaderProvider = () => Record<string, string>;
let headerProvider: HeaderProvider = () => ({});

export function setHeaderProvider(provider: HeaderProvider): void {
  headerProvider = provider;
}

export function toApiError(error: unknown): ApiError {
  if (error instanceof ApiError) return error;
  if (error instanceof AxiosError) {
    const response = error.response;
    if (!response) {
      return new ApiError(0, 'network_error', 'The server could not be reached.', null, null);
    }
    if (isApiErrorBody(response.data)) {
      const { code, message, details, request_id } = response.data.error;
      return new ApiError(response.status, code, message, details, request_id);
    }
    return new ApiError(response.status, 'http_error', `Request failed (${response.status}).`, null, null);
  }
  return new ApiError(0, 'unknown_error', 'Unexpected error.', null, null);
}

/** A failed file download carries the error envelope as a Blob: read it, so its message is shown. */
async function readBlobError(error: unknown): Promise<unknown> {
  if (error instanceof AxiosError && error.response?.data instanceof Blob) {
    try {
      error.response.data = JSON.parse(await error.response.data.text());
    } catch {
      // Not JSON: the status alone describes it.
    }
  }
  return error;
}

export function createApiClient(baseURL: string = config.apiBaseUrl): AxiosInstance {
  const instance = axios.create({
    baseURL,
    timeout: 30_000,
    headers: { Accept: 'application/json' },
    // Never send cookies cross-site; authentication uses explicit headers.
    withCredentials: false,
  });
  instance.interceptors.request.use((request) => {
    for (const [name, value] of Object.entries(headerProvider())) {
      request.headers.set(name, value);
    }
    return request;
  });
  instance.interceptors.response.use(
    (response) => response,
    async (error: unknown) => Promise.reject(toApiError(await readBlobError(error))),
  );
  return instance;
}

/** Shared client used by all features. */
export const api = createApiClient();
