import SearchOutlined from '@mui/icons-material/SearchOutlined';
import Alert from '@mui/material/Alert';
import Avatar from '@mui/material/Avatar';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Card from '@mui/material/Card';
import Checkbox from '@mui/material/Checkbox';
import Chip from '@mui/material/Chip';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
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
import type { Member } from '../../shared/api/types';
import { useApi } from '../../shared/api/useApi';
import { ActionError, Loadable, PanelHeader } from '../../shared/ui/common';
import { humanize } from '../../shared/ui/format';
import { useAction } from '../../shared/ui/useAction';
import { AddMembersDialog } from './AddMembersDialog';
import { MEMBER_ROLES, PHASE_ROLES, ROLE_HELP, initials, signOffGaps } from './memberRoles';
import { SignOffGap } from './SignOffGap';

function RolesDialog({ projectId, member, onClose, onSaved }: {
  projectId: string;
  member: Member;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [roles, setRoles] = useState<string[]>(member.project_roles.filter((r) => MEMBER_ROLES.includes(r)));
  const action = useAction();
  // Roles from later phases that this person already holds are kept as they are.
  const others = member.project_roles.filter((r) => !MEMBER_ROLES.includes(r));
  const toggle = (r: string) => setRoles((cur) => (cur.includes(r) ? cur.filter((x) => x !== r) : [...cur, r]));
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="sm" aria-labelledby="member-roles-title">
      <DialogTitle id="member-roles-title">Roles for {member.display_name}</DialogTitle>
      <DialogContent>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
          A role decides what the person can do in this project.
        </Typography>
        <Stack spacing={0.5}>
          {MEMBER_ROLES.map((r) => (
            <Box key={r} component="label" sx={{ display: 'flex', alignItems: 'flex-start', gap: 1, py: 0.5, cursor: 'pointer' }}>
              <Checkbox size="small" checked={roles.includes(r)} onChange={() => toggle(r)} slotProps={{ input: { 'aria-label': humanize(r) } }} />
              <div>
                <Typography variant="body2" sx={{ fontWeight: 600 }}>{humanize(r)}</Typography>
                <Typography variant="body2" color="text.secondary">{ROLE_HELP[r]}</Typography>
              </div>
            </Box>
          ))}
        </Stack>
        <ActionError error={action.error} />
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button variant="contained" disabled={roles.length === 0 || action.busy}
          onClick={() => void action.run(() => endpoints.saveMember(projectId, member.user_id, [...roles, ...others]), onSaved)}>
          Save
        </Button>
      </DialogActions>
    </Dialog>
  );
}

/** Asked before someone is taken out of the project. */
function RemoveDialog({ projectId, member, onClose, onRemoved }: {
  projectId: string; member: Member; onClose: () => void; onRemoved: () => void;
}) {
  const action = useAction();
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="xs" aria-labelledby="remove-member-title">
      <DialogTitle id="remove-member-title">Remove {member.display_name}?</DialogTitle>
      <DialogContent>
        <Typography variant="body2">
          They lose their roles in this project. Their account and everything they wrote are kept, and you can add them again later.
        </Typography>
        <ActionError error={action.error} />
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button variant="contained" color="error" disabled={action.busy}
          onClick={() => void action.run(() => endpoints.removeMember(projectId, member.user_id), onRemoved)}>
          Remove
        </Button>
      </DialogActions>
    </Dialog>
  );
}

/** Who belongs to a project and in which roles. Managing it needs project.manage (project
 * manager, product owner or administrator); the API enforces this and audits every change. */
const PAGE_SIZES = [10, 25, 50];

export function MembersSection({ projectId, canManage }: { projectId: string; canManage: boolean }) {
  const [tick, setTick] = useState(0);
  const members = useApi(() => endpoints.members(projectId), `${projectId}|${tick}`);
  // Templates say who signs off. If they cannot be read, the page works without the warning.
  const templates = useApi(() => endpoints.templates(), 'templates');
  const [editing, setEditing] = useState<Member | null>(null);
  const [removing, setRemoving] = useState<Member | null>(null);
  const [adding, setAdding] = useState(false);
  const [notice, setNotice] = useState<string>();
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
            {canManage && <Button size="small" variant="contained" sx={{ whiteSpace: 'nowrap' }} onClick={() => { setNotice(undefined); setAdding(true); }}>+ Add members</Button>}
          </Stack>
        } />
      <Loadable state={members}>
        {(list) => {
          const held = new Set(list.flatMap((m) => m.project_roles));
          const gaps = signOffGaps(templates.data ?? [], list.map((m) => ({ name: m.display_name, roles: m.project_roles })));
          const missing = PHASE_ROLES.filter((r) => !held.has(r) && !gaps.some((g) => g.role === r));
          const term = search.trim().toLowerCase();
          const found = term
            ? list.filter((m) => [m.display_name, m.email, m.job_title ?? '', ...m.project_roles.map(humanize)]
              .some((v) => v.toLowerCase().includes(term)))
            : list;
          const visible = found.slice(page * pageSize, page * pageSize + pageSize);
          return (
            <>
              {notice && <Alert severity="success" sx={{ m: 2.5 }} onClose={() => setNotice(undefined)}>{notice}</Alert>}
              {gaps.length > 0 && <Box sx={{ mx: 2.5, mt: 2.5 }}><SignOffGap gaps={gaps} /></Box>}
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
                            <Button size="small" color="error" onClick={() => { setNotice(undefined); setRemoving(m); }}>Remove</Button>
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
              {adding && (
                <AddMembersDialog projectId={projectId} members={list} templates={templates.data ?? []}
                  onClose={() => setAdding(false)}
                  onAdded={(names) => { setAdding(false); setNotice(`Added ${names.join(', ')}.`); refresh(); }} />
              )}
              {editing && (
                <RolesDialog projectId={projectId} member={editing} onClose={() => setEditing(null)}
                  onSaved={() => { setEditing(null); refresh(); }} />
              )}
              {removing && (
                <RemoveDialog projectId={projectId} member={removing} onClose={() => setRemoving(null)}
                  onRemoved={() => { setRemoving(null); refresh(); }} />
              )}
            </>
          );
        }}
      </Loadable>
    </Card>
  );
}
