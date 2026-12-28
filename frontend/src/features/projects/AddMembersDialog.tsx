import CheckOutlined from '@mui/icons-material/CheckOutlined';
import SearchOutlined from '@mui/icons-material/SearchOutlined';
import Avatar from '@mui/material/Avatar';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Checkbox from '@mui/material/Checkbox';
import Chip from '@mui/material/Chip';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import InputAdornment from '@mui/material/InputAdornment';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import { useState } from 'react';

import { endpoints } from '../../shared/api/endpoints';
import type { DirectoryUser, Member, Template } from '../../shared/api/types';
import { useApi } from '../../shared/api/useApi';
import { ActionError, Empty, Loadable } from '../../shared/ui/common';
import { humanize } from '../../shared/ui/format';
import { useAction } from '../../shared/ui/useAction';
import { MEMBER_ROLES, PHASE_ROLES, ROLE_HELP, initials, signOffGaps, suggestedRoles } from './memberRoles';
import { SignOffGap } from './SignOffGap';

/** The API adds at most this many people in one request. */
const MAX_AT_ONCE = 50;

function RoleChips({ name, roles, onToggle }: { name: string; roles: string[]; onToggle: (role: string) => void }) {
  return (
    <Stack direction="row" role="group" aria-label={`Roles for ${name}`} sx={{ gap: 0.75, flexWrap: 'wrap' }}>
      {MEMBER_ROLES.map((r) => {
        const on = roles.includes(r);
        return (
          <Tooltip key={r} title={ROLE_HELP[r] ?? ''} describeChild>
            <Chip size="small" clickable role="checkbox" aria-checked={on} label={humanize(r)} onClick={() => onToggle(r)}
              color={on ? 'primary' : 'default'} variant={on ? 'filled' : 'outlined'} icon={on ? <CheckOutlined /> : undefined} />
          </Tooltip>
        );
      })}
    </Stack>
  );
}

function PersonRow({ person, roles, disabled, onTick, onToggleRole }: {
  person: DirectoryUser;
  /** The roles chosen for this person; undefined while they are not ticked. */
  roles?: string[];
  disabled: boolean;
  onTick: () => void;
  onToggleRole: (role: string) => void;
}) {
  const picked = roles !== undefined;
  return (
    <Box component="li" sx={{ border: 1, borderRadius: 2, borderColor: picked ? 'primary.main' : 'divider', bgcolor: picked ? 'action.hover' : 'background.paper' }}>
      <Box component="label" sx={{ display: 'flex', alignItems: 'center', gap: 1.25, px: 1, py: 0.75, cursor: disabled ? 'default' : 'pointer' }}>
        <Checkbox size="small" checked={picked} disabled={disabled} onChange={onTick} slotProps={{ input: { 'aria-label': `Add ${person.display_name}` } }} />
        <Avatar aria-hidden sx={{ width: 32, height: 32, fontSize: 13, fontWeight: 600, bgcolor: 'primary.light', color: 'primary.dark' }}>
          {initials(person.display_name)}
        </Avatar>
        <Box sx={{ minWidth: 0 }}>
          <Typography variant="body2" sx={{ fontWeight: 600 }}>{person.display_name}</Typography>
          <Typography variant="body2" color="text.secondary" sx={{ overflowWrap: 'anywhere' }}>
            {[person.job_title, person.email].filter(Boolean).join(' · ')}
          </Typography>
        </Box>
      </Box>
      {picked && (
        <Box sx={{ px: 1.5, pb: 1.5, pl: { xs: 1.5, sm: 6.5 } }}>
          <RoleChips name={person.display_name} roles={roles} onToggle={onToggleRole} />
          {roles.length === 0 && (
            <Typography variant="caption" color="error" component="p" sx={{ mt: 0.75 }}>Choose at least one role.</Typography>
          )}
        </Box>
      )}
    </Box>
  );
}

/** Add one or more people to a project, each with their own roles. They are saved together: if one
 * cannot be added, none are. Mount it when it opens, so every opening starts empty. */
export function AddMembersDialog({ projectId, members, templates, onClose, onAdded }: {
  projectId: string;
  /** People already in the project: not offered again, and their roles count as covered. */
  members: Member[];
  /** Say which roles sign off requirements. */
  templates: Template[];
  onClose: () => void;
  onAdded: (names: string[]) => void;
}) {
  const directory = useApi(() => endpoints.directory(), projectId);
  const [picked, setPicked] = useState<Record<string, string[]>>({});
  const [search, setSearch] = useState('');
  const action = useAction();
  const ids = Object.keys(picked);
  const incomplete = ids.some((id) => picked[id]?.length === 0);
  const covered = new Set([...members.flatMap((m) => m.project_roles), ...Object.values(picked).flat()]);
  const missing = PHASE_ROLES.filter((r) => !covered.has(r));
  const gaps = signOffGaps(templates, [
    ...members.map((m) => ({ name: m.display_name, roles: m.project_roles })),
    ...(directory.data?.items ?? []).filter((p) => p.id in picked).map((p) => ({ name: p.display_name, roles: picked[p.id] ?? [] })),
  ]);
  const tick = (p: DirectoryUser) => setPicked((cur) => {
    if (!(p.id in cur)) return { ...cur, [p.id]: suggestedRoles(p.job_title) };
    return Object.fromEntries(Object.entries(cur).filter(([id]) => id !== p.id));
  });
  const toggleRole = (id: string, role: string) => setPicked((cur) => {
    const roles = cur[id] ?? [];
    return { ...cur, [id]: roles.includes(role) ? roles.filter((r) => r !== role) : [...roles, role] };
  });
  const save = () => {
    const names = (directory.data?.items ?? []).filter((p) => p.id in picked).map((p) => p.display_name);
    void action.run(
      () => endpoints.addMembers(projectId, ids.map((id) => ({ user_id: id, project_roles: picked[id] ?? [] }))),
      () => onAdded(names),
    );
  };
  const close = () => { if (!action.busy) onClose(); };
  return (
    <Dialog open onClose={close} fullWidth maxWidth="sm" aria-labelledby="add-members-title">
      <DialogTitle id="add-members-title" sx={{ pb: 0.5 }}>Add members</DialogTitle>
      <Box sx={{ px: 3, pb: 2 }}>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
          Tick everyone you want to add, then check their roles. A role decides what the person can do in this project.
        </Typography>
        <TextField fullWidth size="small" autoFocus placeholder="Search name, email or job title" value={search}
          onChange={(e) => setSearch(e.target.value)}
          slotProps={{
            htmlInput: { 'aria-label': 'Search people' },
            input: { startAdornment: <InputAdornment position="start"><SearchOutlined fontSize="small" /></InputAdornment> },
          }} />
      </Box>
      <DialogContent dividers sx={{ minHeight: 240 }}>
        <Loadable state={directory}>
          {(page) => {
            const people = page.items.filter((p) => !members.some((m) => m.user_id === p.id));
            const term = search.trim().toLowerCase();
            // Ticked people stay in view whatever is searched, so nobody is added unnoticed.
            const shown = people.filter((p) => p.id in picked
              || [p.display_name, p.email, p.job_title ?? ''].some((v) => v.toLowerCase().includes(term)));
            if (people.length === 0) return <Empty>Everyone is already in this project.</Empty>;
            return (
              <>
                {shown.length === 0 ? <Empty>No people match "{search.trim()}".</Empty> : (
                  <Stack component="ul" aria-label="People" spacing={1} sx={{ listStyle: 'none', p: 0, m: 0 }}>
                    {shown.map((p) => (
                      <PersonRow key={p.id} person={p} roles={picked[p.id]}
                        disabled={action.busy || (!(p.id in picked) && ids.length >= MAX_AT_ONCE)}
                        onTick={() => tick(p)} onToggleRole={(r) => toggleRole(p.id, r)} />
                    ))}
                  </Stack>
                )}
                {page.total > page.items.length && (
                  <Typography variant="caption" color="text.secondary" component="p" sx={{ mt: 1.5 }}>
                    Showing the first {page.items.length} of {page.total} people.
                  </Typography>
                )}
              </>
            );
          }}
        </Loadable>
      </DialogContent>
      <Box sx={{ px: 3, pt: 1.5 }}>
        <Typography variant="body2" color="text.secondary" aria-live="polite">
          {missing.length > 0 ? `Roles nobody has yet: ${missing.map(humanize).join(', ')}` : 'Every requirement role is covered.'}
        </Typography>
        <SignOffGap gaps={gaps} />
        <ActionError error={action.error} />
      </Box>
      <DialogActions sx={{ px: 3, pb: 2 }}>
        <Typography variant="body2" sx={{ flexGrow: 1, fontWeight: 600 }}>{ids.length} selected</Typography>
        <Button onClick={close} disabled={action.busy}>Cancel</Button>
        <Button variant="contained" disabled={ids.length === 0 || incomplete || action.busy} onClick={save}>
          {action.busy ? 'Adding…' : ids.length > 1 ? `Add ${ids.length} members` : 'Add member'}
        </Button>
      </DialogActions>
    </Dialog>
  );
}
