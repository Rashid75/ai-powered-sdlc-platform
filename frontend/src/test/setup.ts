import '@testing-library/jest-dom/vitest';

import { cleanup, configure } from '@testing-library/react';
import { afterEach, vi } from 'vitest';

// Screens load several API calls; under a parallel full run 1s is too tight for findBy*.
configure({ asyncUtilTimeout: 3000 });

// No test talks to a real backend: sign-in config resolves to "local, nobody signed in".
// Individual tests override endpoints they need with vi.mocked(...).
vi.mock('../shared/api/endpoints', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../shared/api/endpoints')>();
  return {
    endpoints: {
      ...actual.endpoints,
      authConfig: vi.fn(() => Promise.resolve({ mode: 'local', dev_users: [] })),
      me: vi.fn(() => Promise.reject(new Error('not signed in'))),
      // Least privilege by default: tests grant the permissions they need.
      projectPermissions: vi.fn(() => Promise.resolve([])),
      // Project pages show the current-system documents; none unless a test says otherwise.
      projectDocuments: vi.fn(() => Promise.resolve([])),
      repositories: vi.fn(() => Promise.resolve([])),
      githubInstallations: vi.fn(() => Promise.resolve([])),
      // The menu counts the signed-in person's tasks on every screen.
      tasks: vi.fn(() => Promise.resolve({ total: 0, items: [] })),
      // Generate uses the questions to say why a part is empty.
      templates: vi.fn(() => Promise.resolve([])),
      questions: vi.fn(() => Promise.resolve([])),
      deletedRequirements: vi.fn(() => Promise.resolve([])),
    },
  };
});

afterEach(() => {
  cleanup();
  window.sessionStorage.clear();
});
