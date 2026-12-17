import CssBaseline from '@mui/material/CssBaseline';
import { ThemeProvider } from '@mui/material/styles';
import { useEffect, useState } from 'react';
import { createBrowserRouter, RouterProvider, type RouterProviderProps } from 'react-router';

import { config } from '../config/env';
import { SessionProvider } from '../features/session/SessionContext';
import { routes } from './router';
import { theme } from './theme';

interface AppProps {
  /** Injectable for tests (memory router). Defaults to a browser router. */
  router?: RouterProviderProps['router'];
}

export function App({ router }: AppProps) {
  const [appRouter] = useState(() => router ?? createBrowserRouter(routes));

  useEffect(() => {
    document.title = `${config.appName} Platform`;
  }, []);

  return (
    <ThemeProvider theme={theme}>
      <CssBaseline />
      <SessionProvider>
        <RouterProvider router={appRouter} />
      </SessionProvider>
    </ThemeProvider>
  );
}
