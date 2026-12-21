import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import { useState } from 'react';

import { endpoints } from '../../shared/api/endpoints';
import type { Requirement } from '../../shared/api/types';
import { ActionError } from '../../shared/ui/common';
import { useAction } from '../../shared/ui/useAction';

/** Set or change a requirement's business objective after it was created (audited by the API).
 * Clearing the box removes it. Generated items do not change: regenerate or re-run the check
 * to use the new objective. */
export function EditObjective({ req, onSaved, size = 'small', variant = 'text' }: {
  req: Requirement;
  onSaved: () => void;
  size?: 'small' | 'medium';
  variant?: 'text' | 'outlined' | 'contained';
}) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState('');
  const action = useAction();
  const current = req.business_objective ?? '';
  const start = () => { setText(current); setOpen(true); };
  const changed = text.trim() !== current.trim();
  return (
    <>
      <Button size={size} variant={variant} onClick={start}>
        {current ? 'Edit business objective' : 'Add business objective'}
      </Button>
      <Dialog open={open} onClose={() => setOpen(false)} fullWidth aria-labelledby="edit-objective-title">
        <DialogTitle id="edit-objective-title">Business objective</DialogTitle>
        <DialogContent>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
            The outcome this requirement must achieve, ideally measurable. The AI uses it when it generates and checks the specification.
          </Typography>
          <TextField fullWidth multiline minRows={2} autoFocus label="Business objective" value={text}
            onChange={(e) => setText(e.target.value)} slotProps={{ htmlInput: { maxLength: 4000 } }}
            placeholder="e.g. Cut lost-card calls to the bank by 50% within three months of launch"
            helperText="Already generated items stay as they are: regenerate or re-run the quality check to use it." />
          <ActionError error={action.error} />
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setOpen(false)}>Cancel</Button>
          <Button variant="contained" disabled={action.busy || !changed}
            onClick={() => void action.run(
              () => endpoints.updateRequirement(req.id, { business_objective: text.trim() || null }),
              () => { setOpen(false); onSaved(); },
            )}>
            Save
          </Button>
        </DialogActions>
      </Dialog>
    </>
  );
}
