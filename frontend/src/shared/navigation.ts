/**
 * Application navigation, defined as data.
 *
 * A later phase enables an item by adding its route and setting `enabled: true`.
 * The layout code does not change. Hiding or disabling an item is for usability only:
 * authorisation is always enforced by the backend.
 */

export type NavIconKey =
  | 'overview'
  | 'projects'
  | 'requirements'
  | 'tasks'
  | 'templates'
  | 'ai'
  | 'architecture'
  | 'development'
  | 'testing';

export interface NavItem {
  readonly id: string;
  readonly label: string;
  readonly path: string;
  readonly icon: NavIconKey;
  readonly enabled: boolean;
  /** Shown only to people holding this global permission (usability only; the API enforces it). */
  readonly permission?: string;
  /** Roadmap phase that delivers this item; shown while the item is disabled. */
  readonly deliveredIn?: string;
}

export interface NavSection {
  readonly id: string;
  readonly title?: string;
  readonly items: readonly NavItem[];
}

export const NAVIGATION: readonly NavSection[] = [
  {
    id: 'requirement-phase',
    items: [
      { id: 'overview', label: 'Overview', path: '/', icon: 'overview', enabled: true },
      { id: 'projects', label: 'Projects & requirements', path: '/projects', icon: 'projects', enabled: true },
      { id: 'tasks', label: 'My tasks', path: '/tasks', icon: 'tasks', enabled: true },
      { id: 'templates', label: 'Templates & policies', path: '/templates', icon: 'templates', enabled: true },
      { id: 'ai-providers', label: 'AI providers', path: '/admin/ai', icon: 'ai', enabled: true, permission: 'ai.configure' },
    ],
  },
  {
    id: 'next-phases',
    title: 'Next phases',
    items: [
      {
        id: 'architecture',
        label: 'Architecture',
        path: '/architecture',
        icon: 'architecture',
        enabled: false,
        deliveredIn: 'Stage 8',
      },
      {
        id: 'development',
        label: 'Development',
        path: '/development',
        icon: 'development',
        enabled: false,
        deliveredIn: 'Stage 8',
      },
      {
        id: 'testing',
        label: 'Testing',
        path: '/testing',
        icon: 'testing',
        enabled: false,
        deliveredIn: 'Stage 8',
      },
    ],
  },
];

/** Returns the label of the enabled nav item matching a path, if any. */
export function findNavLabel(pathname: string): string | undefined {
  if (pathname === '/requirements/new') return 'Requirements › New requirement';
  if (pathname.startsWith('/requirements/')) return 'Requirement workspace';
  if (pathname.startsWith('/projects/')) return 'Project';
  if (pathname === '/admin/ai') return 'AI providers';
  if (pathname === '/notifications') return 'Notifications';
  for (const section of NAVIGATION) {
    for (const item of section.items) {
      if (item.enabled && item.path === pathname) {
        return item.label;
      }
    }
  }
  return undefined;
}
