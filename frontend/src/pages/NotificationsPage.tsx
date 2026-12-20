import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Card from '@mui/material/Card';
import Chip from '@mui/material/Chip';
import List from '@mui/material/List';
import ListItem from '@mui/material/ListItem';
import ListItemButton from '@mui/material/ListItemButton';
import Pagination from '@mui/material/Pagination';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import { useState } from 'react';
import { Link as RouterLink } from 'react-router';

import { RequireUser } from '../features/session/RequireUser';
import { useSession } from '../features/session/useSession';
import type { Notification } from '../shared/api/types';
import { useNotifications } from '../shared/api/useNotifications';
import { ActionError, Loadable, PanelHeader } from '../shared/ui/common';
import { daysUntil, timeAgo } from '../shared/ui/dates';
import { useAction } from '../shared/ui/useAction';

const PAGE_SIZE = 25;

const DAYS = ['Today', 'Yesterday', 'Earlier'] as const;
function dayOf(note: Notification): (typeof DAYS)[number] {
  const d = new Date(note.created_at);
  const days = daysUntil(`${d.getFullYear()}-${d.getMonth() + 1}-${d.getDate()}`);
  return days >= 0 ? 'Today' : days === -1 ? 'Yesterday' : 'Earlier';
}

function NotificationRow({ note, onRead }: { note: Notification; onRead: (id: string) => void }) {
  const unread = !note.read_at;
  const read = () => { if (unread) onRead(note.id); };
  const content = (
    <>
      <Box aria-hidden sx={{ width: 8, height: 8, mt: 0.875, flexShrink: 0, borderRadius: '50%', bgcolor: unread ? 'primary.main' : 'transparent' }} />
      <Box sx={{ minWidth: 0 }}>
        <Typography variant="body2" sx={{ fontWeight: unread ? 600 : 400, color: 'text.primary', overflowWrap: 'anywhere' }}>
          {unread && <Box component="span" sx={{ position: 'absolute', width: 1, height: 1, overflow: 'hidden', clipPath: 'inset(50%)' }}>Unread: </Box>}
          {note.title}
        </Typography>
        {note.body && (
          <Typography variant="body2" sx={{ color: 'text.secondary',
            display: '-webkit-box', WebkitLineClamp: 3, WebkitBoxOrient: 'vertical', overflow: 'hidden', whiteSpace: 'pre-wrap', overflowWrap: 'anywhere',
          }}>
            {note.body}
          </Typography>
        )}
        <Typography variant="caption" component="time" dateTime={note.created_at} title={new Date(note.created_at).toLocaleString()} sx={{ color: 'text.secondary' }}>
          {dayOf(note) === 'Yesterday'
            ? new Date(note.created_at).toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })
            : timeAgo(note.created_at)}
        </Typography>
      </Box>
    </>
  );
  const sx = { px: 2.5, py: 1.25, gap: 1.25, alignItems: 'flex-start' } as const;
  return (
    <ListItem disablePadding divider>
      {note.link
        ? <ListItemButton component={RouterLink} to={note.link} onClick={read} sx={sx}>{content}</ListItemButton>
        : <ListItemButton onClick={read} sx={sx}>{content}</ListItemButton>}
    </ListItem>
  );
}

function NotificationsView() {
  const { devUser } = useSession();
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [page, setPage] = useState(1);
  const { state, markRead, markAllRead } = useNotifications(devUser, {
    limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE, unread_only: unreadOnly,
  });
  const action = useAction();
  const unread = state.data?.unread ?? 0;
  const show = (only: boolean) => { setUnreadOnly(only); setPage(1); };
  const chip = (only: boolean, label: string) => (
    <Chip label={label} onClick={() => show(only)} aria-pressed={unreadOnly === only}
      color={unreadOnly === only ? 'primary' : 'default'} variant={unreadOnly === only ? 'filled' : 'outlined'} />
  );
  return (
    <Card>
      <PanelHeader title="All notifications" count={unread ? `${unread} unread` : undefined}
        action={unread > 0 && (
          <Button size="small" disabled={action.busy} onClick={() => void action.run(markAllRead, () => setPage(1))}>Mark all read</Button>
        )} />
      <Stack direction="row" role="group" aria-label="Filter notifications" sx={{ gap: 1, px: 2.5, py: 1.5, borderBottom: 1, borderColor: 'divider' }}>
        {chip(false, 'All')}
        {chip(true, 'Unread')}
      </Stack>
      <ActionError error={action.error} />
      <Loadable state={state}>
        {({ items, total }) => (
          <>
            {items.length === 0 && (
              <Typography variant="body2" sx={{ color: 'text.secondary', px: 2.5, py: 5, textAlign: 'center' }}>
                {unreadOnly ? 'You have read everything.' : 'No notifications yet.'}
              </Typography>
            )}
            {DAYS.map((day) => ({ day, rows: items.filter((n) => dayOf(n) === day) })).filter((g) => g.rows.length > 0).map(({ day, rows }) => (
              <Box key={day} component="section" aria-label={day}>
                <Typography variant="body2" component="h3" sx={{
                  px: 2.5, py: 1, fontWeight: 600, color: 'text.secondary', bgcolor: 'background.default', borderBottom: 1, borderColor: 'divider',
                }}>
                  {day}
                </Typography>
                <List disablePadding aria-label={`${day} notifications`}>
                  {rows.map((n) => <NotificationRow key={n.id} note={n} onRead={(id) => void action.run(() => markRead(id))} />)}
                </List>
              </Box>
            ))}
            {total > PAGE_SIZE && (
              <Stack sx={{ alignItems: 'center', p: 1.5 }}>
                <Pagination count={Math.ceil(total / PAGE_SIZE)} page={page} onChange={(_, p) => setPage(p)} aria-label="Notification pages" />
              </Stack>
            )}
          </>
        )}
      </Loadable>
    </Card>
  );
}

export function NotificationsPage() {
  return (
    <Stack spacing={3} sx={{ maxWidth: 1000 }}>
      <div>
        <Typography variant="h1" gutterBottom>Notifications</Typography>
        <Typography sx={{ color: 'text.secondary' }}>What happened on the requirements you are involved in.</Typography>
      </div>
      <RequireUser><NotificationsView /></RequireUser>
    </Stack>
  );
}
