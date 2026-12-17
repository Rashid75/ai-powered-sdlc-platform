import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import MenuItem from '@mui/material/MenuItem';
import Stack from '@mui/material/Stack';
import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableHead from '@mui/material/TableHead';
import TableRow from '@mui/material/TableRow';
import TextField from '@mui/material/TextField';
import { useState } from 'react';
import { Link as RouterLink, useNavigate } from 'react-router';

import { RequireUser } from '../features/session/RequireUser';
import { useSession } from '../features/session/useSession';
import { endpoints } from '../shared/api/endpoints';
import { useApi } from '../shared/api/useApi';
import { ActionError, Empty, Loadable, Section, StatusChip } from '../shared/ui/common';
import { humanize } from '../shared/ui/format';
import { useAction } from '../shared/ui/useAction';

function CreateProject({ open, onClose }: { open: boolean; onClose: () => void }) {
  const navigate = useNavigate();
  const [form, setForm] = useState({ key: '', name: '', description: '', data_classification: 'confidential' });
  const action = useAction();
  const submit = () =>
    action.run(async () => {
      const p = await endpoints.createProject(form);
      void navigate(`/projects/${p.id}`);
    });
  return (
    <Dialog open={open} onClose={onClose} fullWidth maxWidth="sm">
      <DialogTitle>New project</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ mt: 1 }}>
          <TextField label="Key" required value={form.key} helperText="2–10 letters or digits, e.g. CBP"
            onChange={(e) => setForm({ ...form, key: e.target.value })} />
          <TextField label="Name" required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          <TextField label="Description" multiline minRows={2} value={form.description}
            onChange={(e) => setForm({ ...form, description: e.target.value })} />
          <TextField select label="Data classification" value={form.data_classification}
            helperText="Controls which AI providers may process this project's content"
            onChange={(e) => setForm({ ...form, data_classification: e.target.value })}>
            {['public', 'internal', 'confidential', 'restricted'].map((c) => (
              <MenuItem key={c} value={c}>{humanize(c)}</MenuItem>
            ))}
          </TextField>
          <ActionError error={action.error} />
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button variant="contained" disabled={action.busy} onClick={() => void submit()}>Create</Button>
      </DialogActions>
    </Dialog>
  );
}

function ProjectList() {
  const { devUser, can } = useSession();
  const projects = useApi(endpoints.projects, devUser ?? '');
  const [open, setOpen] = useState(false);
  return (
    <Section title="Projects" action={can('project.create') && (
      <Button variant="contained" onClick={() => setOpen(true)}>New project</Button>
    )}>
      <Loadable state={projects}>
        {(page) => page.items.length === 0 ? <Empty>You are not a member of any project yet.</Empty> : (
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>Key</TableCell><TableCell>Name</TableCell><TableCell>Classification</TableCell>
                <TableCell>My roles</TableCell><TableCell>Status</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {page.items.map((p) => (
                <TableRow key={p.id} hover>
                  <TableCell><RouterLink to={`/projects/${p.id}`}>{p.key}</RouterLink></TableCell>
                  <TableCell>{p.name}</TableCell>
                  <TableCell>{humanize(p.data_classification)}</TableCell>
                  <TableCell>{p.my_roles.map(humanize).join(', ') || '–'}</TableCell>
                  <TableCell><StatusChip value={p.status} /></TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Loadable>
      <CreateProject open={open} onClose={() => setOpen(false)} />
    </Section>
  );
}

export function ProjectsPage() {
  return <RequireUser><ProjectList /></RequireUser>;
}
