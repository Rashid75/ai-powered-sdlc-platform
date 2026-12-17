import { createContext } from 'react';

import type { AuthConfig, Me } from '../../shared/api/types';

export interface Session {
  config: AuthConfig | undefined;
  me: Me | undefined;
  devUser: string | null;
  mfa: boolean;
  ready: boolean;
  switchUser: (email: string | null) => void;
  setMfa: (value: boolean) => void;
  can: (permission: string) => boolean;
}

export const SessionContext = createContext<Session | undefined>(undefined);
