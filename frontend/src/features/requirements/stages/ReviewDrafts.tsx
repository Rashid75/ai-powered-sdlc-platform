import Button from '@mui/material/Button';
import Checkbox from '@mui/material/Checkbox';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import MenuItem from '@mui/material/MenuItem';
import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableHead from '@mui/material/TableHead';
import TableRow from '@mui/material/TableRow';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import { useState } from 'react';

import { endpoints } from '../../../shared/api/endpoints';
import type { Question, Requirement } from '../../../shared/api/types';
import { useApi } from '../../../shared/api/useApi';
import { ActionError, Loadable } from '../../../shared/ui/common';
import { humanize } from '../../../shared/ui/format';
import { useAction } from '../../../shared/ui/useAction';

/** Who a draft goes to when sent, as the API decides it: its own person, else the stakeholder in
 * its suggested role, else the business analyst on the list, else the requirement owner. */
function plannedOwner(q: Question, byRole: Map<string, string>, fallback: string): string {
  return q.owner_id ?? (q.suggested_role ? byRole.get(q.suggested_role) : undefined) ?? fallback;
}

interface Props {
  req: Requirement;
  drafts: Question[];
  onClose: () => void;
  onSent: (notice: string) => void;
}

/** Check who each unsent question goes to, change the person or leave some unsent, and send
 * the rest, without leaving the board. */
export function ReviewDrafts({ req, drafts, onClose, onSent }: Props) {
  const state = useApi(
    () => Promise.all([endpoints.members(req.project_id), endpoints.stakeholders(req.id)]),
    `${req.project_id}|${req.id}`,
  );
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="md">
      <DialogTitle>Review drafts before sending</DialogTitle>
      <Loadable state={state}>
        {([members, overview]) => {
          const rows = overview.assignments.filter((a) => a.status !== 'removed');
          const byRole = new Map<string, string>();
          for (const a of rows) if (!byRole.has(a.role)) byRole.set(a.role, a.user_id);
          const fallback = byRole.get('business_analyst') ?? req.owner_id;
          const planned = Object.fromEntries(drafts.map((q) => [q.id, plannedOwner(q, byRole, fallback)]));
          return <Review req={req} drafts={drafts} members={members} planned={planned} onClose={onClose} onSent={onSent} />;
        }}
      </Loadable>
    </Dialog>
  );
}

function Review({ req, drafts, members, planned, onClose, onSent }: Props & {
  members: { user_id: string; display_name: string; project_roles: string[] }[];
  planned: Record<string, string>;
}) {
  const [owner, setOwner] = useState<Record<string, string>>(planned);
  const [send, setSend] = useState<Set<string>>(new Set(drafts.map((q) => q.id)));
  const action = useAction();
  const name = (id: string) => members.find((m) => m.user_id === id)?.display_name ?? 'someone';
  const chosen = drafts.filter((q) => send.has(q.id));
  const ready = chosen.length > 0 && chosen.every((q) => owner[q.id]);
  const toggle = (id: string) => setSend((s) => {
    const next = new Set(s);
    if (next.has(id)) next.delete(id); else next.add(id);
    return next;
  });
  const submit = () => {
    let notice = '';
    void action.run(async () => {
      // Record each person first (also for drafts routed by role), then send them together.
      for (const q of chosen) {
        if (owner[q.id] !== q.owner_id) await endpoints.updateQuestion(req.id, q.id, { owner_id: owner[q.id] });
      }
      await endpoints.sendQuestions(req.id, chosen.map((q) => q.id));
      const people = [...new Set(chosen.map((q) => name(owner[q.id] ?? '')))];
      notice = `Sent ${chosen.map((q) => q.key).join(', ')} to ${people.join(' and ')}.`;
    }, () => { onSent(notice); onClose(); });
  };
  return (
    <>
      <DialogContent>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
          Ticked questions are sent now and each person is notified. Untick one to keep it as a draft.
        </Typography>
        <Table size="small" aria-label="Drafts to send">
          <TableHead>
            <TableRow>
              <TableCell padding="checkbox">Send</TableCell>
              <TableCell>Question</TableCell>
              <TableCell sx={{ minWidth: 220 }}>Goes to</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {drafts.map((q) => (
              <TableRow key={q.id}>
                <TableCell padding="checkbox">
                  <Checkbox checked={send.has(q.id)} onChange={() => toggle(q.id)}
                    slotProps={{ input: { 'aria-label': `Send ${q.key}` } }} />
                </TableCell>
                <TableCell>
                  <Typography variant="body2"><strong>{q.key}</strong> · {q.text}</Typography>
                  {q.is_mandatory && <Typography variant="caption" color="text.secondary">Mandatory</Typography>}
                </TableCell>
                <TableCell>
                  <TextField select size="small" fullWidth value={owner[q.id] ?? ''}
                    onChange={(e) => setOwner({ ...owner, [q.id]: e.target.value })}
                    slotProps={{ htmlInput: { 'aria-label': `Person for ${q.key}` } }}
                    helperText={!q.owner_id && q.suggested_role ? `Picked by role: ${humanize(q.suggested_role)}` : undefined}>
                    {members.map((m) => <MenuItem key={m.user_id} value={m.user_id}>{m.display_name}</MenuItem>)}
                  </TextField>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        <ActionError error={action.error} />
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button variant="contained" disabled={!ready || action.busy} onClick={submit}>
          Send {chosen.length} question{chosen.length === 1 ? '' : 's'}
        </Button>
      </DialogActions>
    </>
  );
}
