import Box from '@mui/material/Box';
import Button, { type ButtonProps } from '@mui/material/Button';
import Card from '@mui/material/Card';
import CardContent from '@mui/material/CardContent';
import Chip from '@mui/material/Chip';
import Paper from '@mui/material/Paper';
import Stack from '@mui/material/Stack';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import type { ReactNode } from 'react';

/** The bar under each stage screen: a summary on the left, Back and the stage's main action. */
export function StageFooter({ summary, children }: { summary?: ReactNode; children: ReactNode }) {
  return (
    <Paper variant="outlined" sx={{
      px: 2.5, py: 1.75, display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap',
      borderRadius: 3, bgcolor: 'background.paper', boxShadow: '0 1px 2px rgba(16, 24, 40, 0.04)',
    }}>
      <Typography variant="body2" color="text.secondary" sx={{ flexGrow: 1 }}>{summary}</Typography>
      {children}
    </Paper>
  );
}

/** A control for an external tool (delivery tool, calendar, email/Teams) that is shown but not built yet.
 * Nothing in the phase depends on it. */
export function ComingLater({ label, ...rest }: { label: string } & ButtonProps) {
  return (
    <Tooltip title="Coming in a later phase. You can continue without it.">
      <span>
        <Button {...rest} disabled>{label}</Button>
      </span>
    </Tooltip>
  );
}

export function LaterPanel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Card variant="outlined" sx={{ borderStyle: 'dashed' }}>
      <CardContent>
        <Stack direction="row" sx={{ alignItems: 'center', gap: 1, mb: 1 }}>
          <Typography variant="h3" component="h2" sx={{ flexGrow: 1 }}>{title}</Typography>
          <Chip size="small" label="Not connected" />
        </Stack>
        <Typography variant="body2" color="text.secondary">{children}</Typography>
      </CardContent>
    </Card>
  );
}

/** Small "label: value" rows for side panels. */
export function Facts({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <Box component="dl" sx={{ m: 0, display: 'grid', gridTemplateColumns: 'auto 1fr', columnGap: 2, rowGap: 0.75 }}>
      {rows.map(([k, v]) => (
        <Box key={k} sx={{ display: 'contents' }}>
          <Typography component="dt" variant="body2" color="text.secondary">{k}</Typography>
          <Typography component="dd" variant="body2" sx={{ m: 0 }}>{v}</Typography>
        </Box>
      ))}
    </Box>
  );
}
