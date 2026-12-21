import AddOutlined from '@mui/icons-material/AddOutlined';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Card from '@mui/material/Card';
import CardActionArea from '@mui/material/CardActionArea';
import Chip from '@mui/material/Chip';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import Grid from '@mui/material/Grid';
import MenuItem from '@mui/material/MenuItem';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import { useState } from 'react';
import { Link as RouterLink, useNavigate } from 'react-router';

import { DeletedProjects } from '../features/projects/ProjectDeletion';
import { RequireUser } from '../features/session/RequireUser';
import { useSession } from '../features/session/useSession';
import { endpoints } from '../shared/api/endpoints';
import type { Project } from '../shared/api/types';
import { useApi } from '../shared/api/useApi';
import { ActionError, Loadable, StatusChip } from '../shared/ui/common';
import { humanize } from '../shared/ui/format';
import { useAction } from '../shared/ui/useAction';

const muted = { color: 'text.secondary' } as const;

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
            {['internal', 'confidential', 'restricted'].map((c) => (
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

function ProjectCard({ p }: { p: Project }) {
  // Only the totals are needed here, so one row is enough.
  const reqs = useApi(() => endpoints.requirements(p.id, { limit: 1 }), p.id);
  const counts = reqs.data?.status_counts ?? {};
  const all = Object.values(counts).reduce((a, b) => a + b, 0);
  const figures: [string, number][] = [
    ['Requirements', all], ['In review', counts.in_review ?? 0], ['Approved', counts.approved ?? 0],
  ];
  return (
    <Card sx={{ height: '100%' }}>
      <CardActionArea component={RouterLink} to={`/projects/${p.id}`} sx={{ height: '100%', display: 'flex', flexDirection: 'column', alignItems: 'stretch', p: 2.5 }}>
        <Stack direction="row" sx={{ alignItems: 'center', gap: 1, mb: 1 }}>
          <Chip size="small" label={p.key} sx={{ bgcolor: 'primary.light', color: 'primary.dark', fontWeight: 600 }} />
          <Typography variant="body2" sx={{ ...muted, flexGrow: 1 }}>{humanize(p.data_classification)} data</Typography>
          {p.status !== 'active' && <StatusChip value={p.status} />}
        </Stack>
        <Typography variant="h3" component="h2" sx={{ color: 'text.primary' }}>{p.name}</Typography>
        <Typography variant="body2" sx={{ ...muted, mt: 0.5, flexGrow: 1, display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden' }}>
          {p.description}
        </Typography>
        <Stack component="dl" direction="row" sx={{ m: 0, mt: 2.5, gap: 4 }}>
          {figures.map(([label, n]) => (
            <Box key={label} sx={{ display: 'flex', flexDirection: 'column-reverse' }}>
              <Typography component="dt" variant="body2" sx={muted}>{label}</Typography>
              <Typography component="dd" sx={{ m: 0, fontWeight: 600, fontSize: 18, color: 'text.primary' }}>{reqs.data ? n : '–'}</Typography>
            </Box>
          ))}
        </Stack>
        <Typography variant="body2" sx={{ ...muted, mt: 2, pt: 1.5, borderTop: 1, borderColor: 'divider' }}>
          {p.my_roles.length ? `Your role: ${p.my_roles.map(humanize).join(', ')}` : 'You have no role in this project'}
        </Typography>
      </CardActionArea>
    </Card>
  );
}

function ProjectList() {
  const { devUser, can } = useSession();
  const projects = useApi(endpoints.projects, devUser ?? '');
  const [open, setOpen] = useState(false);
  return (
    <Stack spacing={3}>
      {can('project.create') && (
        <Button variant="contained" startIcon={<AddOutlined />} onClick={() => setOpen(true)} sx={{ alignSelf: 'flex-start' }}>New project</Button>
      )}
      <Loadable state={projects}>
        {(page) => page.items.length === 0 ? (
          <Card sx={{ px: 2.5, py: 6, textAlign: 'center' }}>
            <Typography variant="h3" component="p">No projects yet</Typography>
            <Typography variant="body2" sx={{ ...muted, mt: 0.5 }}>Projects appear here once you create one or a project manager adds you.</Typography>
          </Card>
        ) : (
          <Grid container spacing={3}>
            {page.items.map((p) => <Grid key={p.id} size={{ xs: 12, md: 6, lg: 4 }}><ProjectCard p={p} /></Grid>)}
          </Grid>
        )}
      </Loadable>
      {can('platform.admin') && <DeletedProjects />}
      <CreateProject open={open} onClose={() => setOpen(false)} />
    </Stack>
  );
}

export function ProjectsPage() {
  return (
    <Stack spacing={3} sx={{ maxWidth: 1280 }}>
      <div>
        <Typography variant="h1" gutterBottom>Projects & requirements</Typography>
        <Typography sx={muted}>Open a project to see its requirements and the people working on them.</Typography>
      </div>
      <RequireUser><ProjectList /></RequireUser>
    </Stack>
  );
}
