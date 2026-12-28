import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import Typography from '@mui/material/Typography';
import { useState } from 'react';

import { looksLikePlaceholder } from './answerRules';

/** Asks before an answer that looks like test text is used. `guard` runs the action at once for a
 * normal answer; otherwise the person goes back to edit it, or continues anyway. */
export function usePlaceholderWarning(continueLabel: string) {
  const [pending, setPending] = useState<{ text: string; go: () => void } | null>(null);
  const guard = (text: string, go: () => void) => {
    if (looksLikePlaceholder(text)) setPending({ text: text.trim(), go });
    else go();
  };
  const dialog = pending && (
    <Dialog open onClose={() => setPending(null)} fullWidth maxWidth="xs" aria-labelledby="placeholder-title">
      <DialogTitle id="placeholder-title">Is this the real answer?</DialogTitle>
      <DialogContent>
        <Typography sx={{ mb: 1.5, p: 1.25, borderRadius: 1, bgcolor: 'action.hover', overflowWrap: 'anywhere' }}>{pending.text}</Typography>
        <Typography variant="body2" color="text.secondary">
          It looks like test or random text. The AI writes the specification from the confirmed answers, so this
          one would leave gaps, such as missing requirements or performance targets.
        </Typography>
      </DialogContent>
      <DialogActions>
        <Button color="inherit" onClick={() => { setPending(null); pending.go(); }}>{continueLabel}</Button>
        <Button variant="contained" autoFocus onClick={() => setPending(null)}>Go back and edit</Button>
      </DialogActions>
    </Dialog>
  );
  return { guard, dialog };
}
