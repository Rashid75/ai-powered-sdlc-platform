import ArrowForward from '@mui/icons-material/ArrowForward';
import AssignmentTurnedInOutlined from '@mui/icons-material/AssignmentTurnedInOutlined';
import ChecklistOutlined from '@mui/icons-material/ChecklistOutlined';
import EditNoteOutlined from '@mui/icons-material/EditNoteOutlined';
import HelpOutlineOutlined from '@mui/icons-material/HelpOutlineOutlined';
import RateReviewOutlined from '@mui/icons-material/RateReviewOutlined';
import TaskAltOutlined from '@mui/icons-material/TaskAltOutlined';
import VerifiedUserOutlined from '@mui/icons-material/VerifiedUserOutlined';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Card from '@mui/material/Card';
import Chip from '@mui/material/Chip';
import List from '@mui/material/List';
import ListItem from '@mui/material/ListItem';
import ListItemButton from '@mui/material/ListItemButton';
import Stack from '@mui/material/Stack';
import type { SvgIconProps } from '@mui/material/SvgIcon';
import Typography from '@mui/material/Typography';
import { useState, type ComponentType } from 'react';
import { Link as RouterLink } from 'react-router';

import { RequireUser } from '../features/session/RequireUser';
import { useSession } from '../features/session/useSession';
import { endpoints } from '../shared/api/endpoints';
import type { Task } from '../shared/api/types';
import { useApi } from '../shared/api/useApi';
import { Loadable, PanelHeader } from '../shared/ui/common';
import { daysUntil, dueLabel } from '../shared/ui/dates';
import { humanize, taskTitle } from '../shared/ui/format';

interface Kind { filter: string; action: string; icon: ComponentType<SvgIconProps> }

const KINDS: Record<string, Kind> = {
  fix_changes: { filter: 'Changes requested', action: 'Open', icon: EditNoteOutlined },
  sign_off: { filter: 'Sign-offs', action: 'Sign off', icon: VerifiedUserOutlined },
  review: { filter: 'Reviews', action: 'Review', icon: RateReviewOutlined },
  answer_question: { filter: 'Questions', action: 'Answer', icon: HelpOutlineOutlined },
  review_drafts: { filter: 'AI drafts', action: 'Check drafts', icon: ChecklistOutlined },
  confirm_items: { filter: 'Items to confirm', action: 'Confirm', icon: AssignmentTurnedInOutlined },
};
const kindOf = (kind: string): Kind => KINDS[kind] ?? { filter: humanize(kind), action: 'Open', icon: AssignmentTurnedInOutlined };

const GROUPS = ['Overdue', 'Due in the next 7 days', 'Due later', 'No due date'] as const;
function groupOf(task: Task): (typeof GROUPS)[number] {
  if (!task.due_date) return 'No due date';
  const days = daysUntil(task.due_date);
  if (days < 0) return 'Overdue';
  return days <= 7 ? 'Due in the next 7 days' : 'Due later';
}

function TaskRow({ task }: { task: Task }) {
  const { icon: Icon, action } = kindOf(task.kind);
  const days = task.due_date ? daysUntil(task.due_date) : undefined;
  const dueColor = days === undefined || days > 1 ? 'default' : days < 0 ? 'error' : 'warning';
  return (
    <ListItem disablePadding divider>
      <ListItemButton component={RouterLink} to={task.link} sx={{ px: 2.5, py: 1.75, gap: 2, alignItems: { xs: 'flex-start', sm: 'center' } }}>
        <Box aria-hidden sx={{
          width: 36, height: 36, flexShrink: 0, borderRadius: 2, display: 'grid', placeItems: 'center',
          bgcolor: 'primary.light', color: 'primary.dark',
        }}>
          <Icon fontSize="small" />
        </Box>
        <Stack direction={{ xs: 'column', sm: 'row' }} sx={{ flexGrow: 1, minWidth: 0, gap: { xs: 1, sm: 2 }, alignItems: { sm: 'center' } }}>
          <Box sx={{ flexGrow: 1, minWidth: 0 }}>
            <Typography sx={{ fontWeight: 600, fontSize: 15, lineHeight: 1.45, color: 'text.primary', overflowWrap: 'anywhere' }}>{taskTitle(task)}</Typography>
            <Typography variant="body2" sx={{ color: 'text.secondary', overflowWrap: 'anywhere' }}>
              {task.requirement_title ? `${task.requirement_key} · ${task.requirement_title}` : task.requirement_key}
            </Typography>
          </Box>
          <Stack direction="row" sx={{ gap: 2, alignItems: 'center', flexShrink: 0 }}>
            {task.due_date && <Chip size="small" variant="outlined" color={dueColor} label={dueLabel(task.due_date)} />}
            <Stack direction="row" component="span" sx={{ gap: 0.5, alignItems: 'center', color: 'primary.dark', fontWeight: 600, fontSize: 14, whiteSpace: 'nowrap' }}>
              {action}<ArrowForward sx={{ fontSize: 16 }} />
            </Stack>
          </Stack>
        </Stack>
      </ListItemButton>
    </ListItem>
  );
}

function AllDone() {
  return (
    <Stack sx={{ alignItems: 'center', textAlign: 'center', px: 3, py: 7, gap: 1 }}>
      <TaskAltOutlined sx={{ fontSize: 40, color: 'success.main' }} />
      <Typography variant="h3" component="p">Nothing needs your attention</Typography>
      <Typography variant="body2" sx={{ color: 'text.secondary', maxWidth: 400 }}>
        Questions, reviews and sign-offs appear here when they are assigned to you.
      </Typography>
      <Button component={RouterLink} to="/projects" variant="outlined" sx={{ mt: 1 }}>View requirements</Button>
    </Stack>
  );
}

function TasksPanel({ tasks }: { tasks: Task[] }) {
  const [chosen, setChosen] = useState<string | null>(null);
  if (tasks.length === 0) return <AllDone />;
  const known = Object.keys(KINDS);
  const kinds = [...new Set(tasks.map((t) => t.kind))].sort((a, b) => known.indexOf(a) - known.indexOf(b));
  // A filter whose last task is gone falls back to everything.
  const filter = chosen && kinds.includes(chosen) ? chosen : null;
  const shown = tasks.filter((t) => !filter || t.kind === filter)
    .sort((a, b) => (a.due_date ?? '9999').localeCompare(b.due_date ?? '9999'));
  const groups = GROUPS.map((name) => ({ name, rows: shown.filter((t) => groupOf(t) === name) })).filter((g) => g.rows.length > 0);
  const chip = (key: string | null, label: string, count: number) => (
    <Chip key={key ?? 'all'} label={`${label} (${count})`} onClick={() => setChosen(key)} aria-pressed={filter === key}
      color={filter === key ? 'primary' : 'default'} variant={filter === key ? 'filled' : 'outlined'} />
  );
  return (
    <>
      {kinds.length > 1 && (
        <Stack direction="row" role="group" aria-label="Filter tasks" sx={{ gap: 1, flexWrap: 'wrap', px: 2.5, py: 1.5, borderBottom: 1, borderColor: 'divider' }}>
          {chip(null, 'All', tasks.length)}
          {kinds.map((k) => chip(k, kindOf(k).filter, tasks.filter((t) => t.kind === k).length))}
        </Stack>
      )}
      {groups.map(({ name, rows }) => (
        <Box key={name} component="section" aria-label={name}>
          {/* One undated group needs no heading: there is nothing to tell it apart from. */}
          {(groups.length > 1 || name !== 'No due date') && (
            <Typography variant="body2" component="h3" sx={{
              px: 2.5, py: 1, fontWeight: 600, bgcolor: 'background.default', borderBottom: 1, borderColor: 'divider',
              color: name === 'Overdue' ? 'error.main' : 'text.secondary',
            }}>
              {name} ({rows.length})
            </Typography>
          )}
          <List disablePadding aria-label={`${name} tasks`}>
            {rows.map((t, i) => <TaskRow key={`${t.kind}-${t.requirement_id}-${t.title}-${i}`} task={t} />)}
          </List>
        </Box>
      ))}
    </>
  );
}

function TasksView() {
  const { devUser } = useSession();
  const tasks = useApi(endpoints.tasks, devUser ?? '');
  const items = tasks.data?.items;
  const overdue = items?.filter((t) => groupOf(t) === 'Overdue').length ?? 0;
  return (
    <Card>
      <PanelHeader title="To do" count={items?.length ? `${items.length} open${overdue ? `, ${overdue} overdue` : ''}` : undefined} />
      <Loadable state={tasks}>{(t) => <TasksPanel tasks={t.items} />}</Loadable>
    </Card>
  );
}

export function TasksPage() {
  return (
    <Stack spacing={3} sx={{ maxWidth: 1000 }}>
      <div>
        <Typography variant="h1" gutterBottom>My tasks</Typography>
        <Typography sx={{ color: 'text.secondary' }}>Questions, reviews and approvals waiting for you, most urgent first.</Typography>
      </div>
      <RequireUser><TasksView /></RequireUser>
    </Stack>
  );
}
