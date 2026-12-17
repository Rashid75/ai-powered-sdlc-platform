import Card from '@mui/material/Card';
import CardActionArea from '@mui/material/CardActionArea';
import CardContent from '@mui/material/CardContent';
import Grid from '@mui/material/Grid';
import LinearProgress from '@mui/material/LinearProgress';
import Stack from '@mui/material/Stack';
import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableHead from '@mui/material/TableHead';
import TableRow from '@mui/material/TableRow';
import Typography from '@mui/material/Typography';
import { Link as RouterLink } from 'react-router';

import { config } from '../config/env';
import { RequireUser } from '../features/session/RequireUser';
import { BackendStatusCard } from '../features/system/BackendStatusCard';
import { endpoints } from '../shared/api/endpoints';
import { useApi } from '../shared/api/useApi';
import { Empty, Loadable, Section, StatusChip } from '../shared/ui/common';
import { humanize } from '../shared/ui/format';
import { useSession } from '../features/session/useSession';

function Stat({ label, value, to }: { label: string; value: number | string; to?: string }) {
  const body = (
    <CardContent>
      <Typography variant="h1" component="p">
        {value}
      </Typography>
      <Typography color="text.secondary">{label}</Typography>
    </CardContent>
  );
  return (
    <Card sx={{ height: '100%' }}>
      {to ? (
        <CardActionArea component={RouterLink} to={to}>
          {body}
        </CardActionArea>
      ) : (
        body
      )}
    </Card>
  );
}

function DashboardView() {
  const { devUser } = useSession();
  const dash = useApi(endpoints.dashboard, devUser ?? '');
  const tasks = useApi(endpoints.tasks, devUser ?? '');
  return (
    <Loadable state={dash}>
      {(d) => (
        <Stack spacing={3}>
          <Grid container spacing={2}>
            <Grid size={{ xs: 6, md: 3 }}>
              <Stat label="My open tasks" value={tasks.data?.total ?? '–'} to="/tasks" />
            </Grid>
            <Grid size={{ xs: 6, md: 3 }}>
              <Stat label="Requirements" value={d.total} to="/projects" />
            </Grid>
            <Grid size={{ xs: 6, md: 3 }}>
              <Stat label="Awaiting sign-off" value={d.awaiting_sign_off} />
            </Grid>
            <Grid size={{ xs: 6, md: 3 }}>
              <Stat label="Approved baselines" value={d.approved} />
            </Grid>
          </Grid>
          <Section title="Requirements by stage">
            {Object.keys(d.by_stage).length === 0 ? (
              <Empty>No requirements yet.</Empty>
            ) : (
              <Stack direction="row" sx={{ gap: 1, flexWrap: 'wrap' }}>
                {Object.entries(d.by_stage).map(([stage, n]) => (
                  <Typography key={stage} variant="body2">
                    {humanize(stage)}: <strong>{n}</strong>
                  </Typography>
                ))}
              </Stack>
            )}
            <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
              Average completeness {d.average_completeness}% · {d.question_drafts_to_review} AI-drafted
              questions waiting for review
            </Typography>
          </Section>
          <Section title="Recently updated">
            {d.recent.length === 0 ? (
              <Empty>Nothing yet.</Empty>
            ) : (
              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell>Key</TableCell>
                    <TableCell>Title</TableCell>
                    <TableCell>Stage</TableCell>
                    <TableCell>Status</TableCell>
                    <TableCell>Completeness</TableCell>
                    <TableCell>Quality</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {d.recent.map((r) => (
                    <TableRow key={r.id} hover>
                      <TableCell>
                        <RouterLink to={`/requirements/${r.id}`}>{r.key}</RouterLink>
                      </TableCell>
                      <TableCell>{r.title}</TableCell>
                      <TableCell>{humanize(r.stage)}</TableCell>
                      <TableCell>
                        <StatusChip value={r.status} />
                      </TableCell>
                      <TableCell sx={{ minWidth: 120 }}>
                        <LinearProgress variant="determinate" value={r.completeness} aria-label="Completeness" />
                      </TableCell>
                      <TableCell>{r.quality ?? '–'}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </Section>
        </Stack>
      )}
    </Loadable>
  );
}

export function OverviewPage() {
  return (
    <Stack spacing={3} sx={{ maxWidth: 1100 }}>
      <div>
        <Typography variant="h1" gutterBottom>
          Welcome to the {config.appName} Platform
        </Typography>
        <Typography color="text.secondary">AI suggests and drafts. People decide.</Typography>
      </div>
      <RequireUser>
        <DashboardView />
      </RequireUser>
      <BackendStatusCard />
    </Stack>
  );
}
