import Alert from '@mui/material/Alert';
import CircularProgress from '@mui/material/CircularProgress';
import type { ReactNode } from 'react';

import { useSession } from './useSession';

export function RequireUser({ children }: { children: ReactNode }) {
  const { ready, me, config } = useSession();
  if (!ready) return <CircularProgress size={24} aria-label="Loading" />;
  if (!me)
    return (
      <Alert severity="info">
        {config?.mode === 'local'
          ? 'Choose a synthetic demo user from the menu at the top right to continue.'
          : 'Sign in to continue.'}
      </Alert>
    );
  return <>{children}</>;
}
