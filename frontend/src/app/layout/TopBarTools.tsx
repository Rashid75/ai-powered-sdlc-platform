import NotificationsNoneOutlined from '@mui/icons-material/NotificationsNoneOutlined';
import SearchOutlined from '@mui/icons-material/SearchOutlined';
import Badge from '@mui/material/Badge';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import DialogContent from '@mui/material/DialogContent';
import IconButton from '@mui/material/IconButton';
import InputAdornment from '@mui/material/InputAdornment';
import List from '@mui/material/List';
import ListItemButton from '@mui/material/ListItemButton';
import ListItemText from '@mui/material/ListItemText';
import Popover from '@mui/material/Popover';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import { useEffect, useState } from 'react';
import { Link as RouterLink, useNavigate } from 'react-router';

import { useSession } from '../../features/session/useSession';
import { endpoints } from '../../shared/api/endpoints';
import type { Requirement } from '../../shared/api/types';
import { useNotifications } from '../../shared/api/useNotifications';

const iconButton = { border: 1, borderColor: 'divider', borderRadius: 2.5, width: 40, height: 40 } as const;

/** Searches requirements by key or title across the projects the person can open. */
export function SearchButton() {
  const { devUser } = useSession();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState('');
  const [results, setResults] = useState<Requirement[] | null>(null);

  useEffect(() => {
    const term = q.trim();
    if (!open || term.length < 2) return;
    let stale = false;
    const t = window.setTimeout(() => {
      void (async () => {
        const projects = (await endpoints.projects()).items;
        const pages = await Promise.all(projects.map((p) => endpoints.requirements(p.id, { q: term, limit: 8 })));
        if (!stale) setResults(pages.flatMap((p) => p.items).slice(0, 12));
      })().catch(() => { if (!stale) setResults([]); });
    }, 250);
    return () => { stale = true; window.clearTimeout(t); };
  }, [q, open]);

  if (!devUser) return null;
  const close = () => { setOpen(false); setQ(''); setResults(null); };
  return (
    <>
      <Button color="inherit" aria-label="Search" onClick={() => setOpen(true)} sx={{ fontWeight: 600, minWidth: 40, gap: 1 }}>
        <SearchOutlined fontSize="small" />
        <Box component="span" sx={{ display: { xs: 'none', sm: 'inline' } }}>Search</Box>
      </Button>
      <Dialog open={open} onClose={close} fullWidth maxWidth="sm">
        <DialogContent>
          <TextField autoFocus fullWidth placeholder="Search requirements by key or title" value={q}
            onChange={(e) => { setQ(e.target.value); if (e.target.value.trim().length < 2) setResults(null); }}
            slotProps={{ htmlInput: { 'aria-label': 'Search requirements' }, input: { startAdornment: <InputAdornment position="start"><SearchOutlined /></InputAdornment> } }} />
          {results !== null && (
            results.length === 0
              ? <Typography color="text.secondary" sx={{ mt: 2 }}>No requirements match.</Typography>
              : (
                <List aria-label="Search results" sx={{ mt: 1 }}>
                  {results.map((r) => (
                    <ListItemButton key={r.id} onClick={() => { close(); void navigate(`/requirements/${r.id}`); }} sx={{ borderRadius: 2 }}>
                      <ListItemText primary={`${r.key} · ${r.title}`} secondary={r.stage.replace(/_/g, ' ')} />
                    </ListItemButton>
                  ))}
                </List>
              )
          )}
        </DialogContent>
      </Dialog>
    </>
  );
}

/** In-app notifications: unread count, the latest 20, mark as read, and the way to the full list. */
export function NotificationsButton() {
  const { devUser } = useSession();
  const navigate = useNavigate();
  const { state: notes, markRead, markAllRead } = useNotifications(devUser);
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  if (!devUser) return null;
  const unread = notes.data?.unread ?? 0;
  const items = notes.data?.items ?? [];
  return (
    <>
      <IconButton aria-label={unread ? `Notifications, ${unread} unread` : 'Notifications'} sx={iconButton}
        onClick={(e) => { setAnchor(e.currentTarget); notes.reload(); }}>
        <Badge color="error" variant="dot" invisible={unread === 0}>
          <NotificationsNoneOutlined fontSize="small" />
        </Badge>
      </IconButton>
      <Popover open={anchor !== null} anchorEl={anchor} onClose={() => setAnchor(null)}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }} transformOrigin={{ vertical: 'top', horizontal: 'right' }}
        slotProps={{ paper: { sx: { width: 360, mt: 1, borderRadius: 3 } } }}>
        <Stack direction="row" sx={{ alignItems: 'center', px: 2, py: 1.5, borderBottom: 1, borderColor: 'divider' }}>
          <Typography variant="h3" sx={{ flexGrow: 1 }}>Notifications</Typography>
          {unread > 0 && (
            <Button size="small" onClick={() => void markAllRead()}>
              Mark all read
            </Button>
          )}
        </Stack>
        {items.length === 0 ? (
          <Typography color="text.secondary" sx={{ p: 2 }}>No notifications.</Typography>
        ) : (
          <List dense sx={{ maxHeight: 400, overflowY: 'auto' }}>
            {items.map((n) => (
              <ListItemButton key={n.id}
                onClick={() => {
                  void markRead(n.id);
                  setAnchor(null);
                  if (n.link) void navigate(n.link);
                }}>
                {!n.read_at && <Box sx={{ width: 8, height: 8, borderRadius: '50%', bgcolor: 'primary.main', mr: 1.25, flexShrink: 0 }} />}
                <ListItemText primary={n.title}
                  secondary={<>{n.body && <Box component="span" sx={{ display: '-webkit-box', WebkitLineClamp: 3, WebkitBoxOrient: 'vertical', overflow: 'hidden', whiteSpace: 'pre-wrap', color: 'text.primary' }}>{n.body}</Box>}{new Date(n.created_at).toLocaleString()}</>}
                  slotProps={{ primary: { sx: { fontWeight: n.read_at ? 400 : 600 } } }} sx={{ ml: n.read_at ? 2.25 : 0 }} />
              </ListItemButton>
            ))}
          </List>
        )}
        <Box sx={{ p: 1, borderTop: 1, borderColor: 'divider' }}>
          <Button fullWidth component={RouterLink} to="/notifications" onClick={() => setAnchor(null)}>See all notifications</Button>
        </Box>
      </Popover>
    </>
  );
}
