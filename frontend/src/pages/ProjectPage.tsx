import Button from '@mui/material/Button';
import LinearProgress from '@mui/material/LinearProgress';
import MenuItem from '@mui/material/MenuItem';
import Stack from '@mui/material/Stack';
import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableHead from '@mui/material/TableHead';
import TableRow from '@mui/material/TableRow';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import { useState } from 'react';
import { Link as RouterLink, useParams } from 'react-router';

import { MembersSection } from '../features/projects/MembersSection';
import { RequireUser } from '../features/session/RequireUser';
import { useSession } from '../features/session/useSession';
import { endpoints } from '../shared/api/endpoints';
import { useApi } from '../shared/api/useApi';
import { ActionError, Empty, Loadable, Section, StatusChip } from '../shared/ui/common';
import { humanize } from '../shared/ui/format';
import { useAction } from '../shared/ui/useAction';

function JiraSettings({ projectId }: { projectId: string }) {
  const [form, setForm] = useState({ mode: 'simulated', jira_project_key: '', base_url: '', account_email: '', secret_ref: '' });
  const action = useAction();
  const [saved, setSaved] = useState(false);
  const save = () =>
    action.run(
      () =>
        endpoints.saveJira(projectId, {
          mode: form.mode,
          jira_project_key: form.jira_project_key,
          base_url: form.base_url || null,
          account_email: form.account_email || null,
          secret_ref: form.secret_ref || null,
        }),
      () => setSaved(true),
    );
  return (
    <Section title="Jira connection">
      <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
        Simulated mode needs no network. Live mode stores only the <em>name</em> of a secret
        (APP_SECRET_&lt;NAME&gt; on the server); the token itself is never entered here.
      </Typography>
      <Stack direction={{ xs: 'column', md: 'row' }} spacing={2}>
        <TextField select size="small" label="Mode" value={form.mode} onChange={(e) => setForm({ ...form, mode: e.target.value })}>
          <MenuItem value="simulated">Simulated</MenuItem>
          <MenuItem value="live">Live</MenuItem>
        </TextField>
        <TextField size="small" label="Jira project key" value={form.jira_project_key}
          onChange={(e) => setForm({ ...form, jira_project_key: e.target.value.toUpperCase() })} />
        {form.mode === 'live' && (
          <>
            <TextField size="small" label="https URL" value={form.base_url} onChange={(e) => setForm({ ...form, base_url: e.target.value })} />
            <TextField size="small" label="Service account email" value={form.account_email}
              onChange={(e) => setForm({ ...form, account_email: e.target.value })} />
            <TextField size="small" label="Secret name" value={form.secret_ref}
              onChange={(e) => setForm({ ...form, secret_ref: e.target.value.toUpperCase() })} />
          </>
        )}
        <Button variant="outlined" disabled={action.busy} onClick={() => void save()}>Save</Button>
      </Stack>
      {saved && !action.error && <Typography color="success.main" sx={{ mt: 1 }}>Saved.</Typography>}
      <ActionError error={action.error} />
    </Section>
  );
}

function ProjectView() {
  const { projectId = '' } = useParams();
  const { devUser, me } = useSession();
  const project = useApi(() => endpoints.project(projectId), `${projectId}|${devUser}`);
  const [search, setSearch] = useState('');
  const reqs = useApi(() => endpoints.requirements(projectId, { q: search || undefined, limit: 100 }), `${projectId}|${search}|${devUser}`);
  const roles = new Set(project.data?.my_roles ?? []);
  const isAdmin = me?.user.global_roles.includes('administrator') ?? false;
  const perms = useApi(() => endpoints.projectPermissions(projectId), `${projectId}|${devUser}`);
  const canManage = perms.data?.includes('project.manage') ?? false;
  return (
    <Loadable state={project}>
      {(p) => (
        <Stack spacing={3}>
          <div>
            <Typography variant="h1">{p.key} · {p.name}</Typography>
            <Typography color="text.secondary">{p.description} · Classification: {humanize(p.data_classification)}</Typography>
          </div>
          <Section title="Requirements" action={
            <>
              <TextField size="small" placeholder="Search" value={search} onChange={(e) => setSearch(e.target.value)} />
              <Button variant="contained" component={RouterLink} to={`/requirements/new?project=${projectId}`}>New requirement</Button>
            </>
          }>
            <Loadable state={reqs}>
              {(list) => list.items.length === 0 ? <Empty>No requirements match.</Empty> : (
                <Table size="small">
                  <TableHead>
                    <TableRow>
                      <TableCell>Key</TableCell><TableCell>Title</TableCell><TableCell>Type</TableCell>
                      <TableCell>Stage</TableCell><TableCell>Status</TableCell><TableCell>Version</TableCell>
                      <TableCell>Completeness</TableCell><TableCell>Owner</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {list.items.map((r) => (
                      <TableRow key={r.id} hover>
                        <TableCell><RouterLink to={`/requirements/${r.id}`}>{r.key}</RouterLink></TableCell>
                        <TableCell>{r.title}</TableCell>
                        <TableCell>{humanize(r.requirement_type)}</TableCell>
                        <TableCell>{humanize(r.stage)}</TableCell>
                        <TableCell><StatusChip value={r.status} /></TableCell>
                        <TableCell>v{r.current_version_label}{r.is_locked ? ' 🔒' : ''}</TableCell>
                        <TableCell sx={{ minWidth: 110 }}>
                          <LinearProgress variant="determinate" value={r.completeness} aria-label="Completeness" />
                        </TableCell>
                        <TableCell>{r.owner_name}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </Loadable>
          </Section>
          <MembersSection projectId={p.id} canManage={canManage} />
          {(roles.has('project_manager') || roles.has('product_owner') || isAdmin) && <JiraSettings projectId={p.id} />}
        </Stack>
      )}
    </Loadable>
  );
}

export function ProjectPage() {
  return <RequireUser><ProjectView /></RequireUser>;
}
