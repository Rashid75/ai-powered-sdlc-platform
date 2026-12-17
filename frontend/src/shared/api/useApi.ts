import { useCallback, useEffect, useState } from 'react';

import { toApiError } from './client';
import type { ApiError } from './errors';

export interface ApiState<T> {
  data: T | undefined;
  error: ApiError | undefined;
  loading: boolean;
  reload: () => void;
}

interface Result<T> {
  token: string;
  data?: T;
  error?: ApiError;
}

/**
 * Runs `load` on mount and whenever `key` changes; exposes loading/error/data and reload().
 * `key` must change whenever the inputs of `load` change (e.g. the project ID).
 * Responses from an older request (stale token) are ignored. The last data stays visible while
 * reloading.
 */
export function useApi<T>(load: () => Promise<T>, key = ''): ApiState<T> {
  const [tick, setTick] = useState(0);
  const token = `${key}#${tick}`;
  const [result, setResult] = useState<Result<T>>();

  useEffect(() => {
    let active = true;
    load().then(
      (data) => {
        if (active) setResult({ token, data });
      },
      (err: unknown) => {
        if (active) setResult((prev) => ({ token, data: prev?.data, error: toApiError(err) }));
      },
    );
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);

  const reload = useCallback(() => setTick((t) => t + 1), []);
  return {
    data: result?.data,
    error: result?.token === token ? result.error : undefined,
    loading: result?.token !== token,
    reload,
  };
}
