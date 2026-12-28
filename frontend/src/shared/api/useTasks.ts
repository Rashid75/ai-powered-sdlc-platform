import { useEffect } from 'react';

import { endpoints } from './endpoints';
import { useApi } from './useApi';

const CHANGED = 'ai-sdlc:tasks-changed';

/** Call after something that can finish or create a task, so every count and list follows. */
export const tasksChanged = () => { window.dispatchEvent(new Event(CHANGED)); };

/** What is waiting for a person. Nothing is loaded while nobody is signed in. `visit` reloads the
 * tasks when it changes. */
export function useTasks(user: string | null | undefined, visit = '') {
  const state = useApi(() => (user ? endpoints.tasks() : Promise.resolve({ total: 0, items: [] })), `${user ?? ''}|${visit}`);
  const { reload } = state;
  useEffect(() => {
    window.addEventListener(CHANGED, reload);
    return () => window.removeEventListener(CHANGED, reload);
  }, [reload]);
  return state;
}
