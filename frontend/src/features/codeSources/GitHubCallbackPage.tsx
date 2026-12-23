import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import { useEffect } from 'react';

import { CHANNEL, MESSAGE_TYPE, type SignInMessage } from './githubSignIn';

/** Where GitHub sends the sign-in popup back. Hands GitHub's one-time code to the connect dialog
 * (same origin only), removes it from the address bar and closes the window. The code is useless
 * on its own: the server also needs its signed state and the person's session. */
export function GitHubCallbackPage() {
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const message: SignInMessage = {
      type: MESSAGE_TYPE,
      code: params.get('code'),
      state: params.get('state'),
      error: params.get('error'),
      installation_id: params.get('installation_id'),
      setup_action: params.get('setup_action'),
    };
    window.history.replaceState(null, '', window.location.pathname);
    if (typeof BroadcastChannel !== 'undefined') {
      const channel = new BroadcastChannel(CHANNEL);
      channel.postMessage(message);
      channel.close();
    }
    const opener = window.opener as Window | null;
    opener?.postMessage(message, window.location.origin);
    window.setTimeout(() => window.close(), 300);
  }, []);
  return (
    <Box sx={{ p: 4 }}>
      <Typography variant="h6" component="h1">GitHub sign-in</Typography>
      <Typography sx={{ mt: 1 }} color="text.secondary">
        This window closes by itself. If it stays open, close it and return to the platform.
      </Typography>
    </Box>
  );
}
