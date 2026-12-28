import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Card from '@mui/material/Card';
import CardActionArea from '@mui/material/CardActionArea';
import Chip from '@mui/material/Chip';
import LinearProgress from '@mui/material/LinearProgress';
import List from '@mui/material/List';
import ListItem from '@mui/material/ListItem';
import ListItemButton from '@mui/material/ListItemButton';
import Stack from '@mui/material/Stack';
import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableContainer from '@mui/material/TableContainer';
import TableHead from '@mui/material/TableHead';
import TableRow from '@mui/material/TableRow';
import Typography from '@mui/material/Typography';
import { Link as RouterLink } from 'react-router';

import { config } from '../config/env';
import { STAGE_LABELS, STAGES } from '../features/requirements/shared';
import { RequireUser } from '../features/session/RequireUser';
import { useSession } from '../features/session/useSession';
import { BackendStatusCard } from '../features/system/BackendStatusCard';
import { endpoints } from '../shared/api/endpoints';
import type { Dashboard, Task } from '../shared/api/types';
import { useApi } from '../shared/api/useApi';
import { useTasks } from '../shared/api/useTasks';
import { EmptyState, Loadable, PanelHeader, StatusChip } from '../shared/ui/common';
import { daysUntil, dueLabel } from '../shared/ui/dates';
import { humanize, taskTitle } from '../shared/ui/format';
import { edge, muted } from '../shared/ui/styles';

const TOP_TASKS = 5;

function Stat({ label, value, to }: { label: string; value: number | string; to?: string }) {
  const body = (
    <Box sx={{ px: 2.5, py: 2 }}>
      <Typography variant="body2" sx={muted}>{label}</Typography>
      <Typography sx={{ fontSize: 28, fontWeight: 700, lineHeight: 1.3 }}>{value}</Typography>
    </Box>
  );
  return <Card>{to ? <CardActionArea component={RouterLink} to={to}>{body}</CardActionArea> : body}</Card>;
}

/** The most urgent tasks first; the full list is My tasks. */
function NextTasks({ tasks }: { tasks: Task[] }) {
  const first = [...tasks]
    .sort((a, b) => (a.due_date ?? '9999').localeCompare(b.due_date ?? '9999'))
    .slice(0, TOP_TASKS);
  return (
    <Card>
      <PanelHeader title="Waiting for you" count={tasks.length ? String(tasks.length) : undefined}
        action={tasks.length > 0 && <Button size="small" component={RouterLink} to="/tasks">See all my tasks</Button>} />
      {first.length === 0 ? <EmptyState title="Nothing is waiting for you">New tasks appear here when someone needs your input.</EmptyState> : (
        <List disablePadding aria-label="Waiting for you">
          {first.map((t, i) => {
            const days = t.due_date ? daysUntil(t.due_date) : undefined;
            return (
              <ListItem key={`${t.link}|${t.title}|${i}`} disablePadding divider={i < first.length - 1}>
                <ListItemButton component={RouterLink} to={t.link} sx={{ px: 2.5, py: 1.25, gap: 2, flexWrap: { xs: 'wrap', sm: 'nowrap' } }}>
                  <Box sx={{ flexGrow: 1, minWidth: 0 }}>
                    <Typography variant="body2" sx={{ fontWeight: 600, color: 'text.primary', overflowWrap: 'anywhere' }}>{taskTitle(t)}</Typography>
                    <Typography variant="body2" sx={muted}>{[t.requirement_key, t.requirement_title].filter(Boolean).join(' · ')}</Typography>
                  </Box>
                  {t.due_date && (
                    <Chip size="small" variant="outlined" label={dueLabel(t.due_date)}
                      color={days === undefined || days > 1 ? 'default' : days < 0 ? 'error' : 'warning'} />
                  )}
                </ListItemButton>
              </ListItem>
            );
          })}
        </List>
      )}
    </Card>
  );
}

function ByStage({ d }: { d: Dashboard }) {
  return (
    <Card>
      <PanelHeader title="Requirements by stage" />
      <Box component="ol" aria-label="Requirements by stage" sx={{
        listStyle: 'none', m: 0, px: 2.5, py: 2, display: 'grid', gap: 2,
        gridTemplateColumns: { xs: 'repeat(3, 1fr)', md: `repeat(${STAGES.length}, 1fr)` },
      }}>
        {STAGES.map((stage) => {
          const n = d.by_stage[stage] ?? 0;
          return (
            <Box component="li" key={stage} sx={{ borderTop: 3, borderColor: n ? 'primary.main' : 'divider', pt: 1 }}>
              <Typography sx={{ fontSize: 20, fontWeight: 600, color: n ? 'text.primary' : 'text.disabled' }}>{n}</Typography>
              <Typography variant="body2" sx={muted}>{STAGE_LABELS[stage]}</Typography>
            </Box>
          );
        })}
      </Box>
      <Typography variant="body2" sx={{ ...muted, px: 2.5, pb: 2 }}>
        Average completeness {d.average_completeness}%
        {d.question_drafts_to_review > 0 && ` · ${d.question_drafts_to_review} AI-drafted questions waiting for review`}
      </Typography>
    </Card>
  );
}

function Recent({ recent }: { recent: Dashboard['recent'] }) {
  return (
    <Card>
      <PanelHeader title="Recently updated" action={<Button size="small" component={RouterLink} to="/projects">All projects</Button>} />
      {recent.length === 0 ? <EmptyState title="No requirements yet">Requirements you can open appear here once they are created.</EmptyState> : (
        <TableContainer>
          <Table size="small" aria-label="Recently updated" sx={edge}>
            <TableHead>
              <TableRow>
                <TableCell>Requirement</TableCell><TableCell>Stage</TableCell><TableCell>Status</TableCell>
                <TableCell>Completeness</TableCell><TableCell align="right">Quality</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {recent.map((r) => (
                <TableRow key={r.id}>
                  <TableCell sx={{ minWidth: 240 }}>
                    <RouterLink to={`/requirements/${r.id}`}>{r.title}</RouterLink>
                    <Typography variant="body2" sx={muted}>{r.key}</Typography>
                  </TableCell>
                  <TableCell sx={{ whiteSpace: 'nowrap' }}>{STAGE_LABELS[r.stage] ?? humanize(r.stage)}</TableCell>
                  <TableCell><StatusChip value={r.status} /></TableCell>
                  <TableCell sx={{ minWidth: 160 }}>
                    <Stack direction="row" sx={{ alignItems: 'center', gap: 1 }}>
                      <LinearProgress variant="determinate" value={r.completeness} aria-label={`Completeness of ${r.title}`}
                        sx={{ flexGrow: 1, height: 6, bgcolor: 'divider' }} />
                      <Typography variant="body2" sx={{ ...muted, minWidth: 36, textAlign: 'right' }}>{r.completeness}%</Typography>
                    </Stack>
                  </TableCell>
                  <TableCell align="right">{r.quality ?? '–'}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableContainer>
      )}
    </Card>
  );
}

function DashboardView() {
  const { devUser } = useSession();
  const dash = useApi(endpoints.dashboard, devUser ?? '');
  const tasks = useTasks(devUser);
  return (
    <Loadable state={dash}>
      {(d) => (
        <Stack spacing={3}>
          <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr 1fr', md: 'repeat(4, 1fr)' } }}>
            <Stat label="My open tasks" value={tasks.data?.total ?? '–'} to="/tasks" />
            <Stat label="Requirements" value={d.total} to="/projects" />
            <Stat label="Awaiting sign-off" value={d.awaiting_sign_off} />
            <Stat label="Approved baselines" value={d.approved} />
          </Box>
          <Loadable state={tasks}>{(t) => <NextTasks tasks={t.items} />}</Loadable>
          <ByStage d={d} />
          <Recent recent={d.recent} />
        </Stack>
      )}
    </Loadable>
  );
}

export function OverviewPage() {
  return (
    <Stack spacing={3} sx={{ maxWidth: 1280 }}>
      <div>
        <Typography variant="h1" gutterBottom>Welcome to the {config.appName} Platform</Typography>
        <Typography sx={muted}>AI suggests and drafts. People decide.</Typography>
      </div>
      <RequireUser>
        <DashboardView />
      </RequireUser>
      <BackendStatusCard />
    </Stack>
  );
}
