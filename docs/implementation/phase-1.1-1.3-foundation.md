# Phases 1.1–1.3 — Foundation (summary)

Delivered and approved one phase at a time on 2026-12-15. The detailed reports are in the
conversation history; this file is the durable summary.

## 1.1 Repository structure
- Monorepo: `frontend/`, `services/`, `docs/` (product, architecture, ADRs 0001–0006), `infra/`.
- `.gitignore` blocks secrets (`.env*` except `.env.example`, keys), mock images and decks.

## 1.2 React application foundation
- React 19, TypeScript 6 (strict), Vite 8, MUI 9, React Router 8, Vitest 5, ESLint 10.
- App shell (sidebar, top bar), navigation defined as data with `enabled` flag + delivering phase,
  validated public config (`src/config/env.ts`), self-hosted Inter font.
- TypeScript held at 6.0.x because typescript-eslint supports `<6.1`.

## 1.3 FastAPI application foundation
- `services/platform-api`: Python 3.12, uv, FastAPI, pydantic-settings, Ruff, mypy strict.
- `create_app()` factory; typed `Settings` (`APP_` prefix, fail fast); JSON logs with request ID
  (never bodies, headers or query strings); one error envelope; `/api/v1/health/live|ready`,
  `/api/v1/meta`; Swagger only when `APP_ENV=local`; CORS allow-list; local developer actor only
  in `local`; automated module-boundary import test.
- Dev dependency `httpx2` (Starlette's recommended test client transport).
