import type { RouteObject } from 'react-router';

import { AiProvidersPage } from '../features/ai/AiProvidersPage';
import { GitHubCallbackPage } from '../features/codeSources/GitHubCallbackPage';
import { NewRequirementPage } from '../features/requirements/NewRequirementPage';
import { RequirementPage } from '../features/requirements/RequirementPage';
import { NotFoundPage } from '../pages/NotFoundPage';
import { NotificationsPage } from '../pages/NotificationsPage';
import { OverviewPage } from '../pages/OverviewPage';
import { ProjectPage } from '../pages/ProjectPage';
import { ProjectsPage } from '../pages/ProjectsPage';
import { TasksPage } from '../pages/TasksPage';
import { TemplatesPage } from '../pages/TemplatesPage';
import { AppLayout } from './layout/AppLayout';

/** Route table. Each feature route has a matching `enabled: true` item in shared/navigation.ts. */
export const routes: RouteObject[] = [
  {
    path: '/',
    element: <AppLayout />,
    children: [
      { index: true, element: <OverviewPage /> },
      { path: 'projects', element: <ProjectsPage /> },
      { path: 'projects/:projectId', element: <ProjectPage /> },
      { path: 'requirements/new', element: <NewRequirementPage /> },
      { path: 'requirements/:requirementId', element: <RequirementPage /> },
      { path: 'tasks', element: <TasksPage /> },
      // Opened from the bell in the top bar, not from the sidebar.
      { path: 'notifications', element: <NotificationsPage /> },
      { path: 'templates', element: <TemplatesPage /> },
      { path: 'admin/ai', element: <AiProvidersPage /> },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
  // The GitHub sign-in popup lands here (outside the app layout); it only hands the result back.
  { path: '/github/callback', element: <GitHubCallbackPage /> },
];
