# Frontend

The single web application for the platform.

**Status:** application shell delivered in **Phase 1.2** (layout, routing, theme, config, tests).
No backend calls yet — the API client arrives in Phase 1.5.

## Stack

React 19 · TypeScript 6 (strict) · Vite 8 · Material UI 9 · React Router 8 ·
Vitest 5 + React Testing Library · ESLint 10

Exact versions are pinned in `package.json` and locked in `package-lock.json`.

## Prerequisites

- Node.js 22 or later (developed on Node 24) and npm 10+

## Commands

Run from `frontend/`:

| Command | What it does |
|---|---|
| `npm install` | Install the locked dependencies |
| `npm run dev` | Start the dev server at http://localhost:5173 |
| `npm run test` | Run the automated tests once |
| `npm run test:watch` | Run tests in watch mode |
| `npm run lint` | ESLint |
| `npm run typecheck` | TypeScript type check (no output files) |
| `npm run build` | Type check and production build into `dist/` |
| `npm run preview` | Serve the production build at http://localhost:4173 |

## Configuration

Copy `.env.example` to `.env.local` to override values. Only `VITE_*` variables reach the
browser and **they are public** — never put secrets, tokens or keys here.

| Variable | Default | Purpose |
|---|---|---|
| `VITE_APP_NAME` | `AI SDLC` | Name shown in the sidebar and browser tab |
| `VITE_API_BASE_URL` | `http://localhost:8000/api/v1` | Backend API base URL (used from Phase 1.5) |

Values are validated at startup in `src/config/env.ts`: an invalid URL, a non-http(s) scheme or
credentials embedded in the URL stop the app with a clear error.

## Layout

```
frontend/src/
├── main.tsx                 # entry point: font, StrictMode, <App/>
├── app/
│   ├── App.tsx              # theme + router providers
│   ├── router.tsx           # route table
│   ├── theme.ts             # colours and typography from the mock screens
│   └── layout/              # AppLayout (shell), Sidebar, TopBar
├── config/env.ts            # validated public configuration
├── shared/navigation.ts     # navigation defined as data (enabled flag + delivering phase)
├── pages/                   # app-level pages: Overview, Not found
└── test/                    # Vitest setup, helpers and tests
```

From Stage 2, business screens go into `src/features/<area>/` (e.g. `features/projects/`),
mirroring the backend modules in [service-boundaries](../docs/architecture/service-boundaries.md).

## How to enable a new section (later phases)

1. Add the route in `src/app/router.tsx`.
2. Set `enabled: true` for the item in `src/shared/navigation.ts`.

Disabled items show a lock and a tooltip naming the phase that delivers them. Hiding or disabling
an item is for usability only — **authorisation is always enforced by the backend**.

## Rules

- No business rules and no secrets in the frontend.
- Talk to the backend only through the versioned API (`/api/v1/...`).
- Fonts and assets are self-hosted (no third-party CDNs).
- Synthetic data only in tests and demos.

## UI reference

See [docs/product/mocks/README.md](../docs/product/mocks/README.md).
