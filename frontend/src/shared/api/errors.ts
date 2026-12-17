/** The backend's single error envelope (see services/platform-api/app/core/errors.py). */
export interface ApiErrorBody {
  error: {
    code: string;
    message: string;
    details: unknown;
    request_id: string | null;
  };
}

/** A normalised API failure. `status` is 0 when the backend could not be reached. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: unknown;
  readonly requestId: string | null;

  constructor(status: number, code: string, message: string, details: unknown, requestId: string | null) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.details = details;
    this.requestId = requestId;
  }
}

export function isApiErrorBody(value: unknown): value is ApiErrorBody {
  if (typeof value !== 'object' || value === null || !('error' in value)) return false;
  const error = (value as { error: unknown }).error;
  return (
    typeof error === 'object' &&
    error !== null &&
    typeof (error as { code?: unknown }).code === 'string' &&
    typeof (error as { message?: unknown }).message === 'string'
  );
}

/** A user-facing sentence for an error, with the request ID for support when there is one. */
export function describeError(error: unknown): string {
  if (error instanceof ApiError) {
    const ref = error.requestId ? ` (reference ${error.requestId})` : '';
    return `${error.message}${ref}`;
  }
  return 'Something went wrong. Please try again.';
}
