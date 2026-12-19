import Box from '@mui/material/Box';
import List from '@mui/material/List';
import ListItemButton from '@mui/material/ListItemButton';
import ListItemText from '@mui/material/ListItemText';
import Stack from '@mui/material/Stack';
import { Link as RouterLink } from 'react-router';

import { RequireUser } from '../features/session/RequireUser';
import { useSession } from '../features/session/useSession';
import { endpoints } from '../shared/api/endpoints';
import { useApi } from '../shared/api/useApi';
import { Empty, Loadable, Section } from '../shared/ui/common';
import { humanize } from '../shared/ui/format';

function TaskList() {
  const { devUser } = useSession();
  const tasks = useApi(endpoints.tasks, devUser ?? '');
  const notes = useApi(endpoints.notifications, devUser ?? '');
  return (
    <Stack spacing={3} sx={{ maxWidth: 1000 }}>
      <Section title="My tasks">
        <Loadable state={tasks}>
          {(t) => t.items.length === 0 ? <Empty>Nothing needs your attention.</Empty> : (
            <List dense>
              {t.items.map((task, i) => (
                <ListItemButton key={`${task.kind}-${task.requirement_id}-${i}`} component={RouterLink} to={task.link}>
                  <ListItemText primary={task.title}
                    secondary={`${humanize(task.kind)}${task.due_date ? ` · due ${task.due_date}` : ''}`} />
                </ListItemButton>
              ))}
            </List>
          )}
        </Loadable>
      </Section>
      <Section title="Notifications">
        <Loadable state={notes}>
          {(n) => n.items.length === 0 ? <Empty>No notifications.</Empty> : (
            <List dense>
              {n.items.map((note) => (
                <ListItemButton key={note.id} component={RouterLink} to={note.link ?? '/'}
                  onClick={() => void endpoints.readNotification(note.id)}>
                  <ListItemText primary={note.title}
                    secondary={<>{note.body && <Box component="span" sx={{ display: 'block', whiteSpace: 'pre-wrap', color: 'text.primary' }}>{note.body}</Box>}{new Date(note.created_at).toLocaleString()}</>}
                    slotProps={{ primary: { sx: { fontWeight: note.read_at ? 400 : 600 } } }} />
                </ListItemButton>
              ))}
            </List>
          )}
        </Loadable>
      </Section>
    </Stack>
  );
}

export function TasksPage() {
  return <RequireUser><TaskList /></RequireUser>;
}
