import Card from '@mui/material/Card';
import CardContent from '@mui/material/CardContent';
import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';

import { describeError } from '../../shared/api/errors';
import { getMeta, getReady } from '../../shared/api/system';
import { useApi } from '../../shared/api/useApi';

/** Shows whether the backend API and its database are reachable. */
export function BackendStatusCard() {
  const status = useApi(async () => {
    const [ready, meta] = await Promise.all([getReady(), getMeta()]);
    return { ready, meta };
  });

  let chip = <Chip size="small" label="Checking…" />;
  if (status.error) {
    chip = <Chip size="small" color="error" label="Unavailable" />;
  } else if (status.data) {
    chip =
      status.data.ready.status === 'ok' ? (
        <Chip size="small" color="success" label="Connected" />
      ) : (
        <Chip size="small" color="warning" label="Degraded" />
      );
  }

  return (
    <Card aria-label="Backend status">
      <CardContent>
        <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mb: 1 }}>
          <Typography variant="h3" component="h2">
            Platform API
          </Typography>
          {chip}
        </Stack>
        {status.error && (
          <Typography color="error" variant="body2">
            {describeError(status.error)}
          </Typography>
        )}
        {status.data && (
          <Typography color="text.secondary" variant="body2">
            {status.data.meta.service} v{status.data.meta.version} · {status.data.meta.environment} ·
            database {status.data.ready.checks.database ?? 'unknown'}
          </Typography>
        )}
      </CardContent>
    </Card>
  );
}
