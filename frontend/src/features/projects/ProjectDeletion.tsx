import DeleteOutlined from '@mui/icons-material/DeleteOutlined';
import RestoreOutlined from '@mui/icons-material/RestoreOutlined';
import Alert from '@mui/material/Alert';
import Button from '@mui/material/Button';
import Card from '@mui/material/Card';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import Stack from '@mui/material/Stack';
import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableHead from '@mui/material/TableHead';
import TableRow from '@mui/material/TableRow';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import { useState } from 'react';
import { useNavigate } from 'react-router';

import { endpoints } from '../../shared/api/endpoints';
import type { Project } from '../../shared/api/types';
import { useApi } from '../../shared/api/useApi';
import { ActionError, PanelHeader } from '../../shared/ui/common';
import { humanize } from '../../shared/ui/format';
import { useAction } from '../../shared/ui/useAction';

/** Project managers and product owners: delete (soft) after typing the key and a reason. */
export function DeleteProjectButton({ project }: { project: Project }) {
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [key, setKey] = useState('');
  const [reason, setReason] = useState('');
  const action = useAction();
  const ready = key === project.key && reason.trim().length >= 10;
  const close = () => { setOpen(false); setKey(''); setReason(''); };
  return (
    <>
      <Button color="error" variant="outlined" startIcon={<DeleteOutlined />} onClick={() => setOpen(true)}>
        Delete project
      </Button>
      <Dialog open={open} onClose={close} fullWidth maxWidth="sm">
        <DialogTitle>Delete {project.name}?</DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ mt: 0.5 }}>
            <Alert severity="warning">
              The project, its requirements, questions and documents disappear for everyone, and nobody can work in it.
              Nothing is erased: records and the audit trail are kept, and an administrator can restore it.
            </Alert>
            <TextField label="Reason" value={reason} onChange={(e) => setReason(e.target.value)} multiline minRows={2}
              helperText="At least 10 characters. Kept with the project and in the audit trail." />
            <TextField label={`Type ${project.key} to confirm`} value={key} onChange={(e) => setKey(e.target.value.toUpperCase())}
              slotProps={{ htmlInput: { 'aria-label': 'Project key to confirm' } }} />
            <ActionError error={action.error} />
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={close}>Cancel</Button>
          <Button color="error" variant="contained" disabled={!ready || action.busy}
            onClick={() => void action.run(() => endpoints.deleteProject(project.id, key, reason.trim()), () => void navigate('/projects'))}>
            Delete project
          </Button>
        </DialogActions>
      </Dialog>
    </>
  );
}

/** Administrators: deleted projects, who deleted them and why, with Restore. */
export function DeletedProjects() {
  const [tick, setTick] = useState(0);
  const deleted = useApi(endpoints.deletedProjects, String(tick));
  const action = useAction();
  const rows = deleted.data ?? [];
  if (rows.length === 0) return null;
  return (
    <Card>
      <PanelHeader title="Deleted projects" />
      <Typography variant="body2" color="text.secondary" sx={{ px: 2.5, pb: 1.5 }}>
        Only administrators see this list. Restoring brings the project back exactly as it was.
      </Typography>
      <Table size="small" aria-label="Deleted projects">
        <TableHead>
          <TableRow>
            <TableCell>Project</TableCell><TableCell>Deleted</TableCell><TableCell>Reason</TableCell><TableCell />
          </TableRow>
        </TableHead>
        <TableBody>
          {rows.map((p) => (
            <TableRow key={p.id}>
              <TableCell>
                <strong>{p.key}</strong> · {p.name}
                <Typography variant="body2" color="text.secondary">{humanize(p.data_classification)} data</Typography>
              </TableCell>
              <TableCell>
                {p.deleted_by_name ?? '—'}
                <Typography variant="body2" color="text.secondary">{p.deleted_at ? new Date(p.deleted_at).toLocaleString() : ''}</Typography>
              </TableCell>
              <TableCell sx={{ maxWidth: 360 }}>{p.delete_reason}</TableCell>
              <TableCell align="right">
                <Button size="small" startIcon={<RestoreOutlined />} disabled={action.busy} aria-label={`Restore ${p.key}`}
                  onClick={() => void action.run(() => endpoints.restoreProject(p.id), () => setTick((t) => t + 1))}>
                  Restore
                </Button>
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      <ActionError error={action.error} />
    </Card>
  );
}
