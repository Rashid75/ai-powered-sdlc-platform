import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react';

import { setHeaderProvider } from '../../shared/api/client';
import { endpoints } from '../../shared/api/endpoints';
import type { AuthConfig, Me } from '../../shared/api/types';
import { SessionContext, type Session } from './context';

/**
 * Who is signed in.
 *
 * Local development: the backend lists synthetic demo users and accepts an `X-Dev-User` header
 * (the backend refuses it outside local/test). The chosen email is kept in sessionStorage only;
 * it is not a credential. OIDC mode (production) is configured by the identity provider
 * integration and never uses this header.
 */
const STORAGE_KEY = 'ai-sdlc.dev-user';
const MFA_KEY = 'ai-sdlc.dev-mfa';

function read(key: string): string | null {
  try {
    return window.sessionStorage.getItem(key);
  } catch {
    return null;
  }
}

function write(key: string, value: string | null): void {
  try {
    if (value === null) window.sessionStorage.removeItem(key);
    else window.sessionStorage.setItem(key, value);
  } catch {
    /* storage disabled: the choice lasts until reload */
  }
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const [config, setConfig] = useState<AuthConfig>();
  const [devUser, setDevUser] = useState<string | null>(() => read(STORAGE_KEY));
  const [mfa, setMfaState] = useState<boolean>(() => read(MFA_KEY) !== 'false');
  const [result, setResult] = useState<{ key: string; me?: Me }>();

  useEffect(() => {
    setHeaderProvider((): Record<string, string> =>
      devUser ? { 'X-Dev-User': devUser, 'X-Dev-MFA': mfa ? 'true' : 'false' } : {},
    );
  }, [devUser, mfa]);

  useEffect(() => {
    endpoints.authConfig().then(setConfig, () => setConfig({ mode: 'local', dev_users: [] }));
  }, []);

  const key = `${devUser ?? ''}|${mfa}`;
  useEffect(() => {
    if (!devUser) return;
    let active = true;
    // The header provider is updated by the effect above, which runs first.
    endpoints.me().then(
      (data) => {
        if (active) setResult({ key, me: data });
      },
      () => {
        if (active) setResult({ key });
      },
    );
    return () => {
      active = false;
    };
  }, [key, devUser]);

  const switchUser = useCallback((email: string | null) => {
    write(STORAGE_KEY, email);
    setDevUser(email);
  }, []);
  const setMfa = useCallback((value: boolean) => {
    write(MFA_KEY, value ? 'true' : 'false');
    setMfaState(value);
  }, []);

  const loaded = !devUser || result?.key === key;
  const me = devUser && result?.key === key ? result.me : undefined;
  const value = useMemo<Session>(
    () => ({
      config,
      me,
      devUser,
      mfa,
      ready: config !== undefined && loaded,
      switchUser,
      setMfa,
      can: (permission) => me?.permissions.includes(permission) ?? false,
    }),
    [config, me, devUser, mfa, loaded, switchUser, setMfa],
  );
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}
