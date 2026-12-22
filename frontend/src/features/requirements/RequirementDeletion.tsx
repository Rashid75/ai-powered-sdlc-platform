import RestoreOutlined from '@mui/icons-material/RestoreOutlined';
import Alert from '@mui/material/Alert';
import Button from '@mui/material/Button';
import Collapse from '@mui/material/Collapse';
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

import { endpoints } from '../../shared/api/endpoints';
import type { Requirement } from '../../shared/api/types';
import { useApi } from '../../shared/api/useApi';
import { ActionError } from '../../shared/ui/common';
import { humanize } from '../../shared/ui/format';
import { useAction } from '../../shared/ui/useAction';

/** Project managers: soft delete after typing the key and a reason. */
export function DeleteRequirementDialog({ req, open, onClose, onDeleted }: {
  req: Requirement; open: boolean; onClose: () => void; onDeleted: () => void;
}) {
  const [key, setKey] = useState('');
  const [reason, setReason] = useState('');
  const action = useAction();
  const ready = key === req.key && reason.trim().length >= 10;
  const close = () => { setKey(''); setReason(''); onClose(); };
  return (
    <Dialog open={open} onClose={close} fullWidth maxWidth="sm">
      <DialogTitle>Delete {req.key}?</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ mt: 0.5 }}>
          <Typography sx={{ fontWeight: 600 }}>{req.title}</Typography>
          <Alert severity="warning">
            It disappears from the project, searches and AI checks, and nobody can work on it. Its open stakeholder
            questions leave everyone's task list. Nothing is erased: versions, answers and the audit trail are kept, and a
            project manager can restore it.
          </Alert>
          <TextField label="Reason" value={reason} onChange={(e) => setReason(e.target.value)} multiline minRows={2}
            helperText="At least 10 characters. Kept with the requirement and in the audit trail." />
          <TextField label={`Type ${req.key} to confirm`} value={key} onChange={(e) => setKey(e.target.value.toUpperCase())}
            slotProps={{ htmlInput: { 'aria-label': 'Requirement key to confirm' } }} />
          <ActionError error={action.error} />
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={close}>Cancel</Button>
        <Button color="error" variant="contained" disabled={!ready || action.busy}
          onClick={() => void action.run(() => endpoints.deleteRequirement(req.id, key, reason.trim()), onDeleted)}>
          Delete requirement
        </Button>
      </DialogActions>
    </Dialog>
  );
}

/** Project managers: the project's deleted requirements, who deleted them and why, with Restore. */
export function DeletedRequirements({ projectId, onRestored }: { projectId: string; onRestored: () => void }) {
  const [tick, setTick] = useState(0);
  const [open, setOpen] = useState(false);
  const deleted = useApi(() => endpoints.deletedRequirements(projectId), `${projectId}|${tick}`);
  const action = useAction();
  const rows = deleted.data ?? [];
  if (rows.length === 0) return null;
  return (
    <Stack sx={{ borderTop: 1, borderColor: 'divider' }}>
      <Button size="small" color="inherit" onClick={() => setOpen((o) => !o)} aria-expanded={open}
        sx={{ alignSelf: 'flex-start', m: 1, ml: 1.5, color: 'text.secondary' }}>
        {open ? 'Hide' : 'Show'} deleted requirements ({rows.length})
      </Button>
      <Collapse in={open} unmountOnExit>
        <Table size="small" aria-label="Deleted requirements">
          <TableHead>
            <TableRow>
              <TableCell sx={{ pl: 2.5 }}>Requirement</TableCell><TableCell>Deleted</TableCell><TableCell>Reason</TableCell><TableCell />
            </TableRow>
          </TableHead>
          <TableBody>
            {rows.map((r) => (
              <TableRow key={r.id}>
                <TableCell sx={{ pl: 2.5 }}>
                  <strong>{r.key}</strong> · {r.title}
                  <Typography variant="body2" color="text.secondary">Was {humanize(r.status).toLowerCase()}</Typography>
                </TableCell>
                <TableCell>
                  {r.deleted_by_name ?? '—'}
                  <Typography variant="body2" color="text.secondary">{new Date(r.deleted_at).toLocaleString()}</Typography>
                </TableCell>
                <TableCell sx={{ maxWidth: 360 }}>{r.delete_reason}</TableCell>
                <TableCell align="right" sx={{ pr: 2.5 }}>
                  <Button size="small" startIcon={<RestoreOutlined />} disabled={action.busy} aria-label={`Restore ${r.key}`}
                    onClick={() => void action.run(() => endpoints.restoreRequirement(r.id), () => { setTick((t) => t + 1); onRestored(); })}>
                    Restore
                  </Button>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        <ActionError error={action.error} />
      </Collapse>
    </Stack>
  );
}
