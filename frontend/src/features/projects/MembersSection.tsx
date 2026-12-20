import Alert from '@mui/material/Alert';
import Autocomplete from '@mui/material/Autocomplete';
import Avatar from '@mui/material/Avatar';
import Button from '@mui/material/Button';
import Card from '@mui/material/Card';
import Checkbox from '@mui/material/Checkbox';
import Chip from '@mui/material/Chip';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import FormControlLabel from '@mui/material/FormControlLabel';
import FormGroup from '@mui/material/FormGroup';
import FormLabel from '@mui/material/FormLabel';
import Stack from '@mui/material/Stack';
import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableContainer from '@mui/material/TableContainer';
import TableHead from '@mui/material/TableHead';
import TableRow from '@mui/material/TableRow';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import { useState } from 'react';

import { endpoints } from '../../shared/api/endpoints';
import type { DirectoryUser, Member } from '../../shared/api/types';
import { useApi } from '../../shared/api/useApi';
import { ActionError, Loadable, PanelHeader } from '../../shared/ui/common';
import { humanize } from '../../shared/ui/format';
import { useAction } from '../../shared/ui/useAction';

/** The roles people take in the business requirement phase (as the API's phase roles), plus the
 * project manager who looks after the project. Other specialists join in later phases. */
const PHASE_ROLES = [
  'product_owner',
  'business_analyst',
  'compliance_officer',
  'security',
  'solution_architect',
  'qa_engineer',
] as const;
const MEMBER_ROLES = ['project_manager', ...PHASE_ROLES];

function RolesDialog({ projectId, member, existing, onClose, onSaved }: {
  projectId: string;
  /** Editing this member's roles; adding a new person when undefined. */
  member?: Member;
  existing: string[];
  onClose: () => void;
  onSaved: () => void;
}) {
  const [person, setPerson] = useState<DirectoryUser | null>(null);
  const [roles, setRoles] = useState<string[]>(member?.project_roles.filter((r) => MEMBER_ROLES.includes(r)) ?? []);
  const directory = useApi(() => (member ? Promise.resolve(null) : endpoints.directory()), `${projectId}|${member?.user_id ?? 'new'}`);
  const action = useAction();
  const options = (directory.data?.items ?? []).filter((u) => !existing.includes(u.id));
  const userId = member?.user_id ?? person?.id;
  // Roles from later phases that this person already holds are kept as they are.
  const others = member?.project_roles.filter((r) => !MEMBER_ROLES.includes(r)) ?? [];
  const toggle = (r: string) => setRoles((cur) => (cur.includes(r) ? cur.filter((x) => x !== r) : [...cur, r]));
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="sm">
      <DialogTitle>{member ? `Roles for ${member.display_name}` : 'Add member'}</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ mt: 1 }}>
          {!member && (
            <Autocomplete
              options={options}
              loading={directory.loading}
              value={person}
              onChange={(_, v) => setPerson(v)}
              getOptionLabel={(u) => `${u.display_name}${u.job_title ? ` · ${u.job_title}` : ''}`}
              isOptionEqualToValue={(a, b) => a.id === b.id}
              renderInput={(params) => <TextField {...params} label="Person" placeholder="Search by name or email" />}
            />
          )}
          <div>
            <FormLabel component="legend">Project roles</FormLabel>
            <FormGroup>
              {MEMBER_ROLES.map((r) => (
                <FormControlLabel key={r} label={humanize(r)}
                  control={<Checkbox checked={roles.includes(r)} onChange={() => toggle(r)} />} />
              ))}
            </FormGroup>
            <Typography variant="caption" color="text.secondary">
              The roles the business requirement phase needs. A role decides what the person can do in this project.
            </Typography>
          </div>
          <ActionError error={action.error} />
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button variant="contained" disabled={!userId || roles.length === 0 || action.busy}
          onClick={() => userId && void action.run(() => endpoints.saveMember(projectId, userId, [...roles, ...others]), onSaved)}>
          {member ? 'Save' : 'Add'}
        </Button>
      </DialogActions>
    </Dialog>
  );
}

const initials = (name: string) => name.split(/\s+/).slice(0, 2).map((w) => w.charAt(0)).join('').toUpperCase();

/** Who belongs to a project and in which roles. Managing it needs project.manage (project
 * manager, product owner or administrator); the API enforces this and audits every change. */
export function MembersSection({ projectId, canManage }: { projectId: string; canManage: boolean }) {
  const [tick, setTick] = useState(0);
  const members = useApi(() => endpoints.members(projectId), `${projectId}|${tick}`);
  const [editing, setEditing] = useState<Member | 'new' | null>(null);
  const action = useAction();
  const refresh = () => setTick((t) => t + 1);
  return (
    <Card>
      <PanelHeader title="Members" count={members.data ? String(members.data.length) : undefined}
        action={canManage && <Button size="small" variant="outlined" onClick={() => setEditing('new')}>+ Add member</Button>} />
      <Loadable state={members}>
        {(list) => {
          const held = new Set(list.flatMap((m) => m.project_roles));
          const missing = PHASE_ROLES.filter((r) => !held.has(r));
          return (
            <>
              {missing.length > 0 && (
                <Alert severity="info" sx={{ m: 2.5 }}>
                  Nobody in this project is a {missing.map(humanize).join(', ')} yet. Templates may require these
                  roles before questions can be sent.
                </Alert>
              )}
              <TableContainer>
                <Table size="small" aria-label="Members">
                  <TableHead>
                    <TableRow>
                      <TableCell sx={{ pl: 2.5 }}>Person</TableCell>
                      <TableCell>Project roles</TableCell>
                      {canManage && <TableCell align="right" sx={{ pr: 2.5 }}>Actions</TableCell>}
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {list.map((m) => (
                      <TableRow key={m.user_id}>
                        <TableCell sx={{ pl: 2.5 }}>
                          <Stack direction="row" sx={{ alignItems: 'center', gap: 1.5 }}>
                            <Avatar aria-hidden sx={{ width: 32, height: 32, fontSize: 13, fontWeight: 600, bgcolor: 'primary.light', color: 'primary.dark' }}>
                              {initials(m.display_name)}
                            </Avatar>
                            <div>
                              <Typography variant="body2" sx={{ fontWeight: 600 }}>{m.display_name}</Typography>
                              <Typography variant="body2" sx={{ color: 'text.secondary' }}>{m.job_title ?? m.email}</Typography>
                            </div>
                          </Stack>
                        </TableCell>
                        <TableCell>
                          <Stack direction="row" sx={{ gap: 0.5, flexWrap: 'wrap' }}>
                            {m.project_roles.map((r) => <Chip key={r} size="small" variant="outlined" label={humanize(r)} />)}
                          </Stack>
                        </TableCell>
                        {canManage && (
                          <TableCell align="right" sx={{ pr: 2.5, whiteSpace: 'nowrap' }}>
                            <Button size="small" onClick={() => setEditing(m)}>Edit roles</Button>
                            <Button size="small" color="error" disabled={action.busy}
                              onClick={() => void action.run(() => endpoints.removeMember(projectId, m.user_id), refresh)}>
                              Remove
                            </Button>
                          </TableCell>
                        )}
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </TableContainer>
              <ActionError error={action.error} />
              {editing && (
                <RolesDialog projectId={projectId} member={editing === 'new' ? undefined : editing}
                  existing={list.map((m) => m.user_id)} onClose={() => setEditing(null)}
                  onSaved={() => { setEditing(null); refresh(); }} />
              )}
            </>
          );
        }}
      </Loadable>
    </Card>
  );
}
