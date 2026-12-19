import Button from '@mui/material/Button';
import Checkbox from '@mui/material/Checkbox';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import FormControlLabel from '@mui/material/FormControlLabel';
import MenuItem from '@mui/material/MenuItem';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import { useState } from 'react';

import { endpoints } from '../../../shared/api/endpoints';
import type { Requirement } from '../../../shared/api/types';
import { useApi } from '../../../shared/api/useApi';
import { ActionError } from '../../../shared/ui/common';
import { humanize } from '../../../shared/ui/format';
import { useAction } from '../../../shared/ui/useAction';

const EMPTY = { text: '', rationale: '', section: '', owner: '', options: '', mandatory: false };

interface Props {
  req: Requirement;
  /** The other questions have gone out already: offer to send this one straight away. */
  live?: boolean;
  /** Called after saving, with a confirmation to show. */
  onAdded: (notice?: string) => void;
}

function AddQuestionDialog({ req, live, onClose, onAdded }: Props & { onClose: () => void }) {
  const [f, setF] = useState(EMPTY);
  const action = useAction();
  const members = useApi(() => endpoints.members(req.project_id), req.project_id);
  const templates = useApi(() => endpoints.templates(), 'templates');
  const sections = (templates.data ?? []).find((t) => t.id === req.template_id)?.mandatory_sections ?? [];
  const ready = f.text.trim().length >= 5;
  const set = (k: keyof typeof EMPTY) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });
  const owner = (members.data ?? []).find((m) => m.user_id === f.owner);
  const save = (send: boolean) => {
    let notice = '';
    void action.run(
      async () => {
        const q = await endpoints.createQuestion(req.id, {
          text: f.text.trim(),
          rationale: f.rationale.trim() || null,
          section: f.section || null,
          owner_id: f.owner || null,
          options: f.options.split('\n').map((o) => o.trim()).filter(Boolean),
          is_mandatory: f.mandatory,
        });
        if (send) await endpoints.sendQuestions(req.id, [q.id]);
        notice = send ? `Sent ${q.key} to ${owner?.display_name ?? 'its owner'}.` : `Saved ${q.key} as a draft.`;
      },
      () => { onAdded(notice); onClose(); },
    );
  };
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="sm">
      <DialogTitle>Add your own question</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ mt: 1 }}>
          <TextField label="Question" required multiline minRows={2} value={f.text} onChange={set('text')}
            placeholder="e.g. Must the PDF be available in Arabic as well as English?" />
          <TextField label="Why are we asking? (optional)" value={f.rationale} onChange={set('rationale')} />
          <TextField select label="Section (optional)" value={f.section} onChange={set('section')}>
            <MenuItem value="">None</MenuItem>
            {sections.map((s) => <MenuItem key={s.key} value={s.key}>{s.title}</MenuItem>)}
          </TextField>
          <TextField select label="Who should answer (optional)" value={f.owner} onChange={set('owner')}
            helperText={live ? 'Needed to send it now.' : 'Leave empty to route it by role when the questions are sent.'}>
            <MenuItem value="">{live ? 'Choose a person' : 'Decide when sending'}</MenuItem>
            {(members.data ?? []).map((m) => (
              <MenuItem key={m.user_id} value={m.user_id}>
                {m.display_name} · {m.project_roles.map(humanize).join(', ')}
              </MenuItem>
            ))}
          </TextField>
          <TextField label="Answer options (optional, one per line)" multiline minRows={2} value={f.options} onChange={set('options')} />
          <FormControlLabel label="Mandatory: must be answered before consolidation"
            control={<Checkbox checked={f.mandatory} onChange={(e) => setF({ ...f, mandatory: e.target.checked })} />} />
          <Typography variant="caption" color="text.secondary">
            {live
              ? 'Add and send notifies the person now. Save as draft keeps it here until you send it.'
              : 'It is saved as a draft and goes out with the other questions when you send them.'}
          </Typography>
          <ActionError error={action.error} />
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        {live ? (
          <>
            <Button variant="outlined" disabled={!ready || action.busy} onClick={() => save(false)}>Save as draft</Button>
            <Button variant="contained" disabled={!ready || !f.owner || action.busy} onClick={() => save(true)}>Add and send</Button>
          </>
        ) : (
          <Button variant="contained" disabled={!ready || action.busy} onClick={() => save(false)}>Add question</Button>
        )}
      </DialogActions>
    </Dialog>
  );
}

/** "+ Add question": a person drafts their own clarification question next to the AI's. */
export function AddQuestion({ fullWidth, ...props }: Props & { fullWidth?: boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button variant="outlined" fullWidth={fullWidth} onClick={() => setOpen(true)}>+ Add question</Button>
      {open && <AddQuestionDialog {...props} onClose={() => setOpen(false)} />}
    </>
  );
}
