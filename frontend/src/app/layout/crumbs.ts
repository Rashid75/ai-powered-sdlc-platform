import { createContext, useContext, useEffect } from 'react';

/** A breadcrumb shown in the top bar. Pages set their own trail with usePageCrumbs. */
export interface Crumb {
  label: string;
  to?: string;
}

export const CrumbsContext = createContext<(crumbs: Crumb[] | null) => void>(() => undefined);

/** Shows `crumbs` in the top bar while the calling page is on screen. */
export function usePageCrumbs(crumbs: Crumb[] | null) {
  const set = useContext(CrumbsContext);
  const key = JSON.stringify(crumbs);
  useEffect(() => {
    set(JSON.parse(key) as Crumb[] | null);
    return () => set(null);
  }, [key, set]);
}
