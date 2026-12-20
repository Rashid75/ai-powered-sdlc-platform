import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';

import { describeError } from '../../shared/api/errors';
import { getMeta, getReady } from '../../shared/api/system';
import { useApi } from '../../shared/api/useApi';
import { muted } from '../../shared/ui/styles';

/** One quiet line: whether the backend API and its database are reachable. */
export function BackendStatusCard() {
  const status = useApi(async () => {
    const [ready, meta] = await Promise.all([getReady(), getMeta()]);
    return { ready, meta };
  });

  let chip = <Chip size="small" variant="outlined" label="Checking…" />;
  if (status.error) {
    chip = <Chip size="small" color="error" label="Unavailable" />;
  } else if (status.data) {
    chip = status.data.ready.status === 'ok'
      ? <Chip size="small" variant="outlined" color="success" label="Connected" />
      : <Chip size="small" color="warning" label="Degraded" />;
  }

  return (
    <Box component="section" aria-label="Backend status">
      <Stack direction="row" sx={{ alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
        <Typography variant="body2" sx={{ fontWeight: 600 }}>Platform API</Typography>
        {chip}
        {status.error && <Typography color="error" variant="body2">{describeError(status.error)}</Typography>}
        {status.data && (
          <Typography variant="body2" sx={muted}>
            {status.data.meta.service} v{status.data.meta.version} · {status.data.meta.environment} ·
            database {status.data.ready.checks.database ?? 'unknown'}
          </Typography>
        )}
      </Stack>
    </Box>
  );
}
