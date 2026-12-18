import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import CardContent from '@mui/material/CardContent';
import Chip, { type ChipProps } from '@mui/material/Chip';
import CircularProgress from '@mui/material/CircularProgress';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import type { ReactNode } from 'react';

import type { ApiState } from '../api/useApi';
import { describeError } from '../api/errors';
import { humanize } from './format';

const COLORS: Record<string, ChipProps['color']> = {
  approved: 'success',
  stakeholder_confirmed: 'success',
  succeeded: 'success',
  answered: 'success',
  extracted: 'success',
  accepted: 'success',
  confirmed: 'success',
  in_review: 'info',
  in_clarification: 'info',
  running: 'info',
  pending: 'info',
  open: 'warning',
  draft: 'default',
  ai_suggestion: 'secondary',
  suggested: 'secondary',
  changes_requested: 'warning',
  partial: 'warning',
  failed: 'error',
  rejected: 'error',
};

export function StatusChip({ value }: { value: string }) {
  return <Chip size="small" label={humanize(value)} color={COLORS[value] ?? 'default'} />;
}

export function Section({ title, subtitle, action, children }: {
  title: string; subtitle?: ReactNode; action?: ReactNode; children: ReactNode;
}) {
  return (
    <Card>
      <CardContent>
        <Stack direction="row" sx={{ alignItems: 'flex-start', mb: 2, gap: 1, flexWrap: 'wrap' }}>
          <Box sx={{ flexGrow: 1 }}>
            <Typography variant="h3" component="h2">{title}</Typography>
            {subtitle && <Typography variant="body2" color="text.secondary" sx={{ mt: 0.25 }}>{subtitle}</Typography>}
          </Box>
          {action}
        </Stack>
        {children}
      </CardContent>
    </Card>
  );
}

export function Loadable<T>({ state, children }: { state: ApiState<T>; children: (data: T) => ReactNode }) {
  if (state.error) return <Alert severity="error">{describeError(state.error)}</Alert>;
  if (state.data === undefined)
    return (
      <Box sx={{ py: 3, textAlign: 'center' }}>
        <CircularProgress size={24} aria-label="Loading" />
      </Box>
    );
  return <>{children(state.data)}</>;
}

export function ActionError({ error }: { error?: string }) {
  return error ? (
    <Alert severity="error" sx={{ my: 1 }}>
      {error}
    </Alert>
  ) : null;
}

export function Empty({ children }: { children: ReactNode }) {
  return (
    <Typography color="text.secondary" sx={{ py: 1 }}>
      {children}
    </Typography>
  );
}
