import ArrowForward from '@mui/icons-material/ArrowForward';
import AssignmentTurnedInOutlined from '@mui/icons-material/AssignmentTurnedInOutlined';
import ChecklistOutlined from '@mui/icons-material/ChecklistOutlined';
import EditNoteOutlined from '@mui/icons-material/EditNoteOutlined';
import HelpOutlineOutlined from '@mui/icons-material/HelpOutlineOutlined';
import MarkChatReadOutlined from '@mui/icons-material/MarkChatReadOutlined';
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
import { useId, useState, type ComponentType } from 'react';
import { Link as RouterLink } from 'react-router';

import { RequireUser } from '../features/session/RequireUser';
import { useSession } from '../features/session/useSession';
import type { Task } from '../shared/api/types';
import { useTasks } from '../shared/api/useTasks';
import { Loadable } from '../shared/ui/common';
import { daysUntil, dueLabel, timeAgo } from '../shared/ui/dates';
import { humanize, taskTitle } from '../shared/ui/format';

interface Kind {
  /** What one task is, above its title. */
  label: string;
  /** The filter for all of them. */
  filter: string;
  action: string;
  icon: ComponentType<SvgIconProps>;
  /** Someone else's work that waits for this person's decision, not work of their own. */
  review?: boolean;
}

const KINDS: Record<string, Kind> = {
  fix_changes: { label: 'Changes requested', filter: 'Changes requested', action: 'Open', icon: EditNoteOutlined },
  answer_question: { label: 'Question', filter: 'Questions', action: 'Answer', icon: HelpOutlineOutlined },
  review_drafts: { label: 'AI drafts', filter: 'AI drafts', action: 'Check drafts', icon: ChecklistOutlined },
  confirm_items: { label: 'Items to confirm', filter: 'Items to confirm', action: 'Confirm', icon: AssignmentTurnedInOutlined },
  sign_off: { label: 'Sign-off', filter: 'Sign-offs', action: 'Sign off', icon: VerifiedUserOutlined, review: true },
  review: { label: 'Requirement review', filter: 'Requirement reviews', action: 'Review', icon: RateReviewOutlined, review: true },
  review_answer: { label: 'Answer', filter: 'Answers', action: 'Review', icon: MarkChatReadOutlined, review: true },
};
const kindOf = (kind: string): Kind =>
  KINDS[kind] ?? { label: humanize(kind), filter: humanize(kind), action: 'Open', icon: AssignmentTurnedInOutlined };

const GROUPS = ['Overdue', 'Due in the next 7 days', 'Due later', 'No due date'] as const;
function groupOf(task: Task): (typeof GROUPS)[number] {
  if (!task.due_date) return 'No due date';
  const days = daysUntil(task.due_date);
  if (days < 0) return 'Overdue';
  return days <= 7 ? 'Due in the next 7 days' : 'Due later';
}

/** The question's own text: its key and who answered it have their own lines. */
function heading(task: Task): string {
  const key = task.question_key ? `${task.question_key}: ` : '';
  const at = key ? task.title.indexOf(key) : -1;
  return at >= 0 ? task.title.slice(at + key.length) : taskTitle(task);
}

function TaskRow({ task }: { task: Task }) {
  const { icon: Icon, action, label, review } = kindOf(task.kind);
  const days = task.due_date ? daysUntil(task.due_date) : undefined;
  const dueColor = days === undefined || days > 1 ? 'default' : days < 0 ? 'error' : 'warning';
  const answered = [task.answered_by && `Answered by ${task.answered_by}`, task.answered_at && timeAgo(task.answered_at)].filter(Boolean).join(' · ');
  return (
    <ListItem disablePadding divider sx={{ '&:last-child': { borderBottom: 0 } }}>
      <ListItemButton component={RouterLink} to={task.link} sx={{ px: 2.5, py: 2, gap: 1.75, alignItems: 'flex-start' }}>
        <Box aria-hidden sx={{
          width: 36, height: 36, flexShrink: 0, borderRadius: 2, display: 'grid', placeItems: 'center',
          bgcolor: review ? '#E3F4F1' : 'primary.light', color: review ? '#0B6B5E' : 'primary.dark',
        }}>
          <Icon fontSize="small" />
        </Box>
        <Box sx={{ flexGrow: 1, minWidth: 0 }}>
          <Stack direction="row" sx={{ gap: 1, alignItems: 'center', minHeight: 24, mb: 0.25 }}>
            <Typography variant="body2" sx={{ flexGrow: 1, color: 'text.secondary', fontWeight: 600 }}>
              {task.question_key ? `${label} · ${task.question_key}` : label}
            </Typography>
            {task.due_date && <Chip size="small" variant="outlined" color={dueColor} label={dueLabel(task.due_date)} />}
          </Stack>
          <Typography sx={{
            fontWeight: 600, fontSize: 15, lineHeight: 1.45, color: 'text.primary', overflowWrap: 'anywhere',
            display: '-webkit-box', WebkitLineClamp: 3, WebkitBoxOrient: 'vertical', overflow: 'hidden',
          }}>
            {heading(task)}
          </Typography>
          {answered && <Typography variant="body2" sx={{ color: 'text.primary', mt: 0.5 }}>{answered}</Typography>}
          <Stack direction="row" sx={{ gap: 2, mt: 0.5, alignItems: 'flex-end' }}>
            <Typography variant="body2" sx={{ flexGrow: 1, minWidth: 0, color: 'text.secondary', overflowWrap: 'anywhere' }}>
              {task.requirement_title ? `${task.requirement_key} · ${task.requirement_title}` : task.requirement_key}
            </Typography>
            <Stack direction="row" component="span" sx={{ gap: 0.5, flexShrink: 0, alignItems: 'center', color: 'primary.dark', fontWeight: 600, fontSize: 14, whiteSpace: 'nowrap' }}>
              {action}<ArrowForward sx={{ fontSize: 16 }} />
            </Stack>
          </Stack>
        </Box>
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
        Questions, answers to review and sign-offs appear here when they are waiting for you.
      </Typography>
      <Button component={RouterLink} to="/projects" variant="outlined" sx={{ mt: 1 }}>View requirements</Button>
    </Stack>
  );
}

/** One of the two halves of the page: its own count, filters and due-date groups. */
function TaskSection({ title, hint, empty, tasks }: { title: string; hint: string; empty: string; tasks: Task[] }) {
  const [chosen, setChosen] = useState<string | null>(null);
  const id = useId();
  const known = Object.keys(KINDS);
  const kinds = [...new Set(tasks.map((t) => t.kind))].sort((a, b) => known.indexOf(a) - known.indexOf(b));
  // A filter whose last task is gone falls back to everything.
  const filter = chosen && kinds.includes(chosen) ? chosen : null;
  const shown = tasks.filter((t) => !filter || t.kind === filter)
    .sort((a, b) => (a.due_date ?? '9999').localeCompare(b.due_date ?? '9999'));
  const groups = GROUPS.map((name) => ({ name, rows: shown.filter((t) => groupOf(t) === name) })).filter((g) => g.rows.length > 0);
  const overdue = tasks.filter((t) => groupOf(t) === 'Overdue').length;
  const chip = (key: string | null, label: string, count: number) => (
    <Chip key={key ?? 'all'} size="small" label={`${label} (${count})`} onClick={() => setChosen(key)} aria-pressed={filter === key}
      color={filter === key ? 'primary' : 'default'} variant={filter === key ? 'filled' : 'outlined'} />
  );
  return (
    <Card component="section" aria-labelledby={id}>
      <Stack direction="row" sx={{ px: 2.5, py: 2, gap: 1.5, alignItems: 'flex-start', borderBottom: 1, borderColor: 'divider' }}>
        <Box sx={{ flexGrow: 1, minWidth: 0 }}>
          <Typography id={id} variant="h3" component="h2">{title}</Typography>
          <Typography variant="body2" sx={{ color: 'text.secondary', mt: 0.25 }}>{hint}</Typography>
        </Box>
        {overdue > 0 && <Chip size="small" color="error" label={`${overdue} overdue`} />}
        <Chip size="small" label={`${tasks.length} open`} />
      </Stack>
      {kinds.length > 1 && (
        <Stack direction="row" role="group" aria-label={`Filter: ${title}`} sx={{ gap: 1, flexWrap: 'wrap', px: 2.5, py: 1.5, borderBottom: 1, borderColor: 'divider' }}>
          {chip(null, 'All', tasks.length)}
          {kinds.map((k) => chip(k, kindOf(k).filter, tasks.filter((t) => t.kind === k).length))}
        </Stack>
      )}
      {tasks.length === 0 && <Typography variant="body2" sx={{ color: 'text.secondary', px: 2.5, py: 5, textAlign: 'center' }}>{empty}</Typography>}
      {groups.map(({ name, rows }) => (
        <Box key={name}>
          {/* One undated group needs no heading: there is nothing to tell it apart from. */}
          {(groups.length > 1 || name !== 'No due date') && (
            <Typography variant="body2" component="h3" sx={{
              px: 2.5, py: 1, fontWeight: 600, bgcolor: 'background.default', borderBottom: 1, borderColor: 'divider',
              color: name === 'Overdue' ? 'error.main' : 'text.secondary',
            }}>
              {name} ({rows.length})
            </Typography>
          )}
          <List disablePadding aria-label={`${title}: ${name}`}>
            {rows.map((t, i) => <TaskRow key={`${t.kind}-${t.requirement_id}-${t.title}-${i}`} task={t} />)}
          </List>
        </Box>
      ))}
    </Card>
  );
}

function TasksView() {
  const { devUser } = useSession();
  const tasks = useTasks(devUser);
  return (
    <Loadable state={tasks}>
      {({ items }) => items.length === 0 ? <Card><AllDone /></Card> : (
        <Box sx={{ display: 'grid', gap: 3, alignItems: 'start', gridTemplateColumns: { xs: 'minmax(0, 1fr)', lg: 'repeat(2, minmax(0, 1fr))' } }}>
          <TaskSection title="To do" hint="Work assigned to you" empty="You have no open work."
            tasks={items.filter((t) => !kindOf(t.kind).review)} />
          <TaskSection title="Waiting for your review" hint="Sent by others for your decision" empty="Nothing is waiting for your review."
            tasks={items.filter((t) => kindOf(t.kind).review)} />
        </Box>
      )}
    </Loadable>
  );
}

export function TasksPage() {
  return (
    <Stack spacing={3}>
      <div>
        <Typography variant="h1" gutterBottom>My tasks</Typography>
        <Typography sx={{ color: 'text.secondary' }}>Your own work and what others sent you to review, most urgent first.</Typography>
      </div>
      <RequireUser><TasksView /></RequireUser>
    </Stack>
  );
}
