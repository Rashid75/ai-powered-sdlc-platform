# Phase 1.5 — Frontend/backend integration

## What was built
- Typed Axios client (`frontend/src/shared/api/client.ts`) with one error envelope
  (`ApiError`: status, code, message, details, request ID), a 30 s timeout, no cookies
  (`withCredentials: false`) and a pluggable header provider used by the sign-in layer.
- `useApi` hook: loading / error / data / reload, ignores stale responses.
- `BackendStatusCard` on the overview page: calls `/api/v1/meta` and `/api/v1/health/ready`.
- Validated public runtime config (`frontend/src/config/env.ts`): only `VITE_*` values, URL must
  be http(s) without embedded credentials.
- Backend CORS restricted to configured origins (`APP_CORS_ORIGINS`), explicit methods and
  headers, no credentials.

## Files
| File | Purpose |
|---|---|
| `frontend/src/shared/api/client.ts`, `errors.ts`, `useApi.ts`, `system.ts` | API client, error model, data hook |
| `frontend/src/features/system/BackendStatusCard.tsx` | Connectivity and readiness display |
| `frontend/src/config/env.ts` | Public config validation |
| `services/platform-api/app/main.py` | CORS middleware |
| `frontend/src/test/*` | Client, config, status card and routing tests |

## Change made later (Stage 6 browser check)
The browser check found that the CORS allow-list did not include the local sign-in headers
(`X-Dev-User`, `X-Dev-MFA`), so preflights failed. They are now allowed **only when
`APP_AUTH_MODE=local`**; in OIDC mode the preflight is refused. Test:
`tests/test_request_id.py::test_cors_allows_dev_headers_only_in_local_auth_mode`.

## Database migrations
None.

## Risk & Controls Note
- **Regulatory/data protection:** no personal data handled in this phase.
- **Security:** no secrets in the frontend; origins allow-listed; no cookies, so no CSRF surface.
- **Data residency:** none.
- **Controls/approvals:** production CORS origins must be set per environment and reviewed.
- **Residual risk:** Low.
