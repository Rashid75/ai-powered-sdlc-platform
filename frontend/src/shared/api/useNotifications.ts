import { useCallback, useEffect } from 'react';

import { endpoints, type NotificationQuery } from './endpoints';
import { useApi } from './useApi';

const CHANGED = 'ai-sdlc:notifications-changed';

/** A person's notifications, newest first. Marking one as read in one place (bell, Notifications screen)
 * refreshes the other. */
export function useNotifications(user: string | null | undefined, query: NotificationQuery = {}) {
  const state = useApi(() => endpoints.notifications(query), `${user ?? ''}|${JSON.stringify(query)}`);
  const { reload } = state;
  useEffect(() => {
    window.addEventListener(CHANGED, reload);
    return () => window.removeEventListener(CHANGED, reload);
  }, [reload]);
  const changed = () => { window.dispatchEvent(new Event(CHANGED)); };
  const markRead = useCallback((id: string) => endpoints.readNotification(id).then(changed), []);
  const markAllRead = useCallback(() => endpoints.readAllNotifications().then(changed), []);
  return { state, markRead, markAllRead };
}
