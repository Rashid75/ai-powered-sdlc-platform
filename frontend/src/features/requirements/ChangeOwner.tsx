import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import MenuItem from '@mui/material/MenuItem';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import { useState } from 'react';

import { endpoints } from '../../shared/api/endpoints';
import type { Requirement } from '../../shared/api/types';
import { useApi } from '../../shared/api/useApi';
import { ActionError } from '../../shared/ui/common';
import { humanize } from '../../shared/ui/format';
import { useAction } from '../../shared/ui/useAction';

/** Hand a requirement to another project member. Mount it when it opens. */
export function ChangeOwnerDialog({ req, suggested = [], onClose, onSaved }: {
  req: Requirement;
  /** Members whose ownership leaves someone else able to review and sign off. */
  suggested?: string[];
  onClose: () => void;
  onSaved: () => void;
}) {
  const members = useApi(() => endpoints.members(req.project_id), req.project_id);
  const [owner, setOwner] = useState(suggested.length === 1 ? suggested[0] ?? '' : '');
  const action = useAction();
  const others = (members.data ?? []).filter((m) => m.user_id !== req.owner_id);
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="sm" aria-labelledby="change-owner-title">
      <DialogTitle id="change-owner-title">Change the owner of {req.key}</DialogTitle>
      <DialogContent>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
          The owner confirms the answers and cannot review or sign off the requirement. {req.owner_name ?? 'The current owner'} owns
          it now. The change is recorded in the audit trail and the new owner is told.
        </Typography>
        <TextField select fullWidth label="New owner" value={others.some((m) => m.user_id === owner) ? owner : ''}
          onChange={(e) => setOwner(e.target.value)} disabled={members.loading}
          helperText={others.length === 0 && !members.loading ? 'Nobody else is in this project yet.' : undefined}>
          {others.map((m) => (
            <MenuItem key={m.user_id} value={m.user_id}>
              {m.display_name} · {m.project_roles.map(humanize).join(', ')}{suggested.includes(m.user_id) ? ' (suggested)' : ''}
            </MenuItem>
          ))}
        </TextField>
        <ActionError error={action.error ?? members.error?.message} />
      </DialogContent>
      <DialogActions>
        <Button color="inherit" onClick={onClose}>Cancel</Button>
        <Button variant="contained" disabled={!owner || action.busy}
          onClick={() => void action.run(() => endpoints.updateRequirement(req.id, { owner_id: owner }), onSaved)}>
          Change owner
        </Button>
      </DialogActions>
    </Dialog>
  );
}
