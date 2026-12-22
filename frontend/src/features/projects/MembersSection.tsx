import SearchOutlined from '@mui/icons-material/SearchOutlined';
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
import InputAdornment from '@mui/material/InputAdornment';
import Stack from '@mui/material/Stack';
import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableContainer from '@mui/material/TableContainer';
import TableHead from '@mui/material/TableHead';
import TablePagination from '@mui/material/TablePagination';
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
const PAGE_SIZES = [10, 25, 50];

export function MembersSection({ projectId, canManage }: { projectId: string; canManage: boolean }) {
  const [tick, setTick] = useState(0);
  const members = useApi(() => endpoints.members(projectId), `${projectId}|${tick}`);
  const [editing, setEditing] = useState<Member | 'new' | null>(null);
  const action = useAction();
  const refresh = () => setTick((t) => t + 1);
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(0);
  const [pageSize, setPageSize] = useState(10);
  return (
    <Card>
      <PanelHeader title="Members" count={members.data ? String(members.data.length) : undefined}
        action={
          <Stack direction="row" spacing={1} sx={{ alignItems: 'center', my: 1 }}>
            <TextField size="small" placeholder="Search name, email or role" value={search}
              onChange={(e) => { setSearch(e.target.value); setPage(0); }} sx={{ width: { xs: 170, sm: 240 } }}
              slotProps={{
                htmlInput: { 'aria-label': 'Search members' },
                input: { startAdornment: <InputAdornment position="start"><SearchOutlined fontSize="small" /></InputAdornment> },
              }} />
            {canManage && <Button size="small" variant="contained" sx={{ whiteSpace: 'nowrap' }} onClick={() => setEditing('new')}>+ Add member</Button>}
          </Stack>
        } />
      <Loadable state={members}>
        {(list) => {
          const held = new Set(list.flatMap((m) => m.project_roles));
          const missing = PHASE_ROLES.filter((r) => !held.has(r));
          const term = search.trim().toLowerCase();
          const found = term
            ? list.filter((m) => [m.display_name, m.email, m.job_title ?? '', ...m.project_roles.map(humanize)]
              .some((v) => v.toLowerCase().includes(term)))
            : list;
          const visible = found.slice(page * pageSize, page * pageSize + pageSize);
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
                      <TableCell sx={{ pl: 2.5, width: 48 }}>#</TableCell>
                      <TableCell>Person</TableCell>
                      <TableCell>Project roles</TableCell>
                      {canManage && <TableCell align="right" sx={{ pr: 2.5 }}>Actions</TableCell>}
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {visible.length === 0 && (
                      <TableRow>
                        <TableCell colSpan={canManage ? 4 : 3} sx={{ py: 4, textAlign: 'center', color: 'text.secondary' }}>
                          No members match "{search.trim()}".
                        </TableCell>
                      </TableRow>
                    )}
                    {visible.map((m, i) => (
                      <TableRow key={m.user_id}>
                        <TableCell sx={{ pl: 2.5, color: 'text.secondary' }}>{page * pageSize + i + 1}</TableCell>
                        <TableCell>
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
              {found.length > 10 && (
                <TablePagination component="div" count={found.length} page={page} rowsPerPage={pageSize}
                  rowsPerPageOptions={PAGE_SIZES} labelRowsPerPage="Per page"
                  onPageChange={(_, p) => setPage(p)}
                  onRowsPerPageChange={(e) => { setPageSize(Number(e.target.value)); setPage(0); }}
                  sx={{ borderTop: 1, borderColor: 'divider' }} />
              )}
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
