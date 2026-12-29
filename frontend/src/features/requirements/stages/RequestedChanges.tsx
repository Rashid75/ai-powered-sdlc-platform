import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Checkbox from '@mui/material/Checkbox';
import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import { useState } from 'react';
import { endpoints } from '../../../shared/api/endpoints';
import type { ChangeRequest } from '../../../shared/api/types';
import { useApi } from '../../../shared/api/useApi';
import { ActionError, Section } from '../../../shared/ui/common';
import { useAction } from '../../../shared/ui/useAction';
import { useSession } from '../../session/useSession';
import type { TabProps } from '../shared';

const WHERE: Record<string, string> = { review: 'review', signoff: 'sign-off' };

function Row({ change, reqId, editable, onDone }: {
  change: ChangeRequest; reqId: string; editable: boolean; onDone: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState('');
  const action = useAction();
  const done = change.status === 'done';
  const save = (isDone: boolean, resolution?: string) =>
    void action.run(() => endpoints.resolveChange(reqId, change.id, isDone, resolution), () => {
      setOpen(false); setNote(''); onDone();
    });
  return (
    <Box sx={{ py: 1, borderTop: 1, borderColor: 'divider' }}>
      <Stack direction="row" sx={{ alignItems: 'flex-start', gap: 1 }}>
        <Checkbox size="small" checked={done || open} disabled={!editable || action.busy} sx={{ p: 0.5 }}
          slotProps={{ input: { 'aria-label': `Done: ${change.text}` } }}
          onChange={(e) => (done ? save(false) : setOpen(e.target.checked))} />
        <Box sx={{ minWidth: 0, flex: 1 }}>
          <Typography variant="body2" sx={{ fontWeight: 500, whiteSpace: 'pre-wrap' }}>{change.text}</Typography>
          <Typography variant="caption" color="text.secondary">
            Asked by {change.requested_by_name ?? 'a reviewer'} in {WHERE[change.stage] ?? change.stage} of v{change.version_label}
          </Typography>
          {done && (
            <Typography variant="body2" color="success.main" sx={{ mt: 0.5, whiteSpace: 'pre-wrap' }}>
              ✓ {change.resolution}
              <Typography component="span" variant="caption" color="text.secondary"> · {change.resolved_by_name}</Typography>
            </Typography>
          )}
          {open && !done && (
            <Stack spacing={1} sx={{ mt: 1 }}>
              <TextField size="small" fullWidth multiline minRows={2} autoFocus label="What did you change?"
                placeholder="e.g. Renamed US-002 and updated AC-003" value={note} onChange={(e) => setNote(e.target.value)} />
              <ActionError error={action.error} />
              <Stack direction="row" spacing={1}>
                <Button size="small" variant="contained" disabled={note.trim().length < 3 || action.busy} onClick={() => save(true, note.trim())}>
                  Mark done
                </Button>
                <Button size="small" onClick={() => { setOpen(false); setNote(''); }}>Cancel</Button>
              </Stack>
            </Stack>
          )}
        </Box>
        {done && <Chip size="small" color="success" variant="outlined" label="Done" />}
      </Stack>
      {!open && <ActionError error={action.error} />}
    </Box>
  );
}

/** Each line of a reviewer's or approver's "Request changes" comment, as a checklist the
 * requirement's owner ticks off (saying what changed) before it is sent for review again. */
export function RequestedChanges({ req, can, refreshKey, onChanged }: Pick<TabProps, 'req' | 'can'> & {
  refreshKey?: unknown; onChanged?: () => void;
}) {
  const { me } = useSession();
  const [tick, setTick] = useState(0);
  const state = useApi(() => endpoints.changeRequests(req.id), `${req.id}|${tick}|${String(refreshKey)}`);
  const list = state.data ?? [];
  if (list.length === 0) return null;
  const open = list.filter((c) => c.status === 'open');
  // Only while reworking: from Validate on, the checklist is the record the reviewers checked.
  const reworking = !req.is_locked && !['validation', 'approval', 'handoff'].includes(req.stage)
    && !['in_review', 'approved', 'rejected'].includes(req.status);
  const isOwner = me?.user.id === req.owner_id;
  const editable = reworking && isOwner && can('requirement.edit');
  const owner = req.owner_name ?? 'the requirement owner';
  // Newest round first: the open ones lead, then what was done before.
  const ordered = [...open, ...list.filter((c) => c.status === 'done').reverse()];
  return (
    <Section title={`Requested changes · ${list.length - open.length} of ${list.length} done`}
      subtitle={open.length ? (isOwner
        ? 'Assigned to you. Tick each one off and say what you changed. Send for review unlocks when all are done.'
        : `Assigned to ${owner}. Send for review unlocks when all are done.`) : 'All requested changes are addressed.'}>
      {open.length > 0 && reworking && !isOwner && (
        <Alert severity="info" sx={{ mb: 1 }}>Only {owner}, who owns this requirement, can mark these as done.</Alert>
      )}
      {ordered.map((c) => (
        <Row key={c.id} change={c} reqId={req.id} editable={editable} onDone={() => { setTick((t) => t + 1); onChanged?.(); }} />
      ))}
    </Section>
  );
}
