import Alert from '@mui/material/Alert';
import Button from '@mui/material/Button';
import Checkbox from '@mui/material/Checkbox';
import Chip from '@mui/material/Chip';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import ListSubheader from '@mui/material/ListSubheader';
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
import { Link as RouterLink, useNavigate } from 'react-router';

import { endpoints } from '../../../shared/api/endpoints';
import type { Assignment, StakeholderOverview } from '../../../shared/api/types';
import { useApi } from '../../../shared/api/useApi';
import { ActionError, Empty, Loadable, Section } from '../../../shared/ui/common';
import { humanize } from '../../../shared/ui/format';
import { useAction } from '../../../shared/ui/useAction';
import { advanceTo, RESPONSIBILITY_LABELS, type TabProps } from '../shared';
import { StageFooter } from './parts';

const RESP_COLOR = { approve: 'primary', review: 'secondary', input: 'default' } as const;

function AddStakeholder({ req, roles, onDone }: { req: TabProps['req']; roles: string[]; onDone: () => void }) {
  const [open, setOpen] = useState(false);
  const [userId, setUserId] = useState('');
  const [role, setRole] = useState('');
  const [reason, setReason] = useState('');
  const members = useApi(() => (open ? endpoints.members(req.project_id) : Promise.resolve([])), `${req.project_id}|${open}`);
  const action = useAction();
  const close = () => { setOpen(false); setUserId(''); setRole(''); setReason(''); };
  const all = members.data ?? [];
  const holders = role ? all.filter((m) => m.project_roles.includes(role)) : [];
  const others = role ? all.filter((m) => !m.project_roles.includes(role)) : [];
  return (
    <>
      <Button variant="outlined" onClick={() => setOpen(true)}>+ Add stakeholder</Button>
      <Dialog open={open} onClose={close} fullWidth maxWidth="sm">
        <DialogTitle>Add stakeholder</DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ mt: 1 }}>
            <TextField select label="Role in this phase" value={role} onChange={(e) => { setRole(e.target.value); setUserId(''); }}
              helperText="Only roles the business requirement phase needs. Other specialists join later phases.">
              {roles.map((r) => <MenuItem key={r} value={r}>{humanize(r)}</MenuItem>)}
            </TextField>
            <TextField select label="Person" value={userId} onChange={(e) => setUserId(e.target.value)} disabled={!role}
              helperText={!role ? 'Choose the role first.' : holders.length === 0
                ? <>Nobody in this project is a {humanize(role)}. A project manager can add one under{' '}
                  <RouterLink to={`/projects/${req.project_id}`}>project members</RouterLink>; meanwhile you can pick someone else.</>
                : undefined}>
              {holders.length > 0 && <ListSubheader>{humanize(role)} in this project</ListSubheader>}
              {holders.map((m) => <MenuItem key={m.user_id} value={m.user_id}>{m.display_name}</MenuItem>)}
              {others.length > 0 && <ListSubheader>Others in the project</ListSubheader>}
              {others.map((m) => (
                <MenuItem key={m.user_id} value={m.user_id}>
                  {m.display_name} · {m.project_roles.map(humanize).join(', ')}
                </MenuItem>
              ))}
            </TextField>
            <TextField label="Why (optional)" value={reason} onChange={(e) => setReason(e.target.value)} />
            <ActionError error={action.error} />
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={close}>Cancel</Button>
          <Button variant="contained" disabled={!userId || !role || action.busy}
            onClick={() => void action.run(
              () => endpoints.assign(req.id, { user_id: userId, role, reason: reason || undefined }),
              () => { close(); onDone(); },
            )}>
            Add
          </Button>
        </DialogActions>
      </Dialog>
    </>
  );
}

function Rows({ rows, included, toggle, editable }: {
  rows: Assignment[]; included: Set<string>; toggle: (id: string) => void; editable: boolean;
}) {
  return (
    <Table size="small" aria-label="Stakeholders">
      <TableHead>
        <TableRow>
          <TableCell padding="checkbox">Include</TableCell>
          <TableCell>Role</TableCell>
          <TableCell>Person</TableCell>
          <TableCell>Responsibility</TableCell>
          <TableCell>Why suggested</TableCell>
          <TableCell align="right">Questions</TableCell>
          <TableCell>Respond by</TableCell>
        </TableRow>
      </TableHead>
      <TableBody>
        {rows.map((a) => {
          const resp = a.responsibility ?? 'input';
          return (
            <TableRow key={a.id} hover>
              <TableCell padding="checkbox">
                <Checkbox checked={a.is_mandatory || included.has(a.id)} disabled={a.is_mandatory || !editable}
                  onChange={() => toggle(a.id)}
                  slotProps={{ input: { 'aria-label': `Include ${humanize(a.role)} ${a.user_name ?? ''}` } }} />
              </TableCell>
              <TableCell>
                <Typography variant="body2" sx={{ fontWeight: 600 }}>{humanize(a.role)}</Typography>
                {a.is_mandatory && <Typography variant="caption" color="text.secondary">Mandatory</Typography>}
              </TableCell>
              <TableCell>{a.user_name ?? '—'}</TableCell>
              <TableCell>
                <Chip size="small" variant="outlined" color={RESP_COLOR[resp as keyof typeof RESP_COLOR] ?? 'default'}
                  label={RESPONSIBILITY_LABELS[resp] ?? humanize(resp)} />
              </TableCell>
              <TableCell sx={{ maxWidth: 320 }}>
                <Typography variant="body2" color="text.secondary">{a.reason ?? (a.origin === 'manual' ? 'Added by the analyst' : '—')}</Typography>
              </TableCell>
              <TableCell align="right">{a.question_count ?? 0}</TableCell>
              <TableCell>{a.respond_by ?? '—'}</TableCell>
            </TableRow>
          );
        })}
      </TableBody>
    </Table>
  );
}

function Screen({ view, req, can, onChanged, refresh }: { view: StakeholderOverview; refresh: () => void } & TabProps) {
  const navigate = useNavigate();
  const action = useAction();
  const rows = view.assignments.filter((a) => a.status !== 'removed');
  // Optional people are ticked by default; the analyst unticks those not needed.
  const [excluded, setExcluded] = useState<Set<string>>(new Set());
  const included = new Set(rows.filter((a) => !excluded.has(a.id)).map((a) => a.id));
  const toggle = (id: string) => setExcluded((s) => {
    const next = new Set(s);
    if (next.has(id)) next.delete(id); else next.add(id);
    return next;
  });
  const editable = can('stakeholder.manage') && !req.is_locked && !['in_review', 'approved', 'rejected'].includes(req.status);
  const kept = rows.filter((a) => a.is_mandatory || included.has(a.id));
  const people = new Set(kept.map((a) => a.user_id)).size;
  const drafts = view.draft_questions ?? 0;
  const missing = (view.mandatory_roles ?? []).filter((r) => !rows.some((a) => a.role === r));
  const send = () =>
    void action.run(async () => {
      if (drafts > 0) await endpoints.sendPlan(req.id, kept.map((a) => a.id));
      await advanceTo(req, 'discovery', drafts > 0 ? `Sent ${drafts} questions to stakeholders` : 'Stakeholders confirmed', endpoints.move);
    }, () => { onChanged(); navigate('?tab=discovery'); });
  return (
    <Stack spacing={2}>
      <Alert severity="info">
        <strong>{view.template_name ?? 'Template'} policy:</strong>{' '}
        {(view.mandatory_roles ?? []).map(humanize).join(', ') || 'no roles'} must take part
        {(view.approval_roles ?? []).length > 0 && <>; {(view.approval_roles ?? []).map(humanize).join(', ')} approve</>}.
        {' '}Suggestions are a starting point: the analyst decides who is involved.
      </Alert>
      <Section title="Who should be involved?" action={editable && (
        <Stack direction="row" spacing={1}>
          {rows.length === 0 && (
            <Button variant="contained" disabled={action.busy}
              onClick={() => void action.run(() => endpoints.applySuggestions(req.id), refresh)}>
              Suggest from template
            </Button>
          )}
          <AddStakeholder req={req} roles={view.phase_roles ?? []} onDone={refresh} />
        </Stack>
      )}>
        {rows.length === 0
          ? <Empty>No stakeholders yet. Use “Suggest from template” to start from the policy roles.</Empty>
          : <Rows rows={rows} included={included} toggle={toggle} editable={editable} />}
        {missing.length > 0 && (
          <Alert severity="warning" sx={{ mt: 2 }}>Mandatory roles without a person: {missing.map(humanize).join(', ')}. Add them with “+ Add stakeholder” to send questions.</Alert>
        )}
      </Section>
      <ActionError error={action.error} />
      <StageFooter summary={`${people} stakeholder${people === 1 ? '' : 's'} will receive ${drafts} question${drafts === 1 ? '' : 's'}`}>
        <Button onClick={() => navigate('?tab=analysis')}>Back</Button>
        {editable && (
          <Button variant="contained" disabled={action.busy || kept.length === 0 || missing.length > 0} onClick={send}>
            {drafts > 0 ? 'Send questions' : 'Continue to discovery'}
          </Button>
        )}
      </StageFooter>
      <Typography variant="caption" color="text.secondary">
        Questions are delivered as in-app notifications and appear in each person’s tasks. Email and Teams delivery come later.
      </Typography>
    </Stack>
  );
}

/** Stage 3 (mock 07): the analyst confirms who takes part, then sends the draft questions. */
export function StakeholdersScreen(props: TabProps) {
  const [tick, setTick] = useState(0);
  const state = useApi(() => endpoints.stakeholders(props.req.id), `${props.req.id}|${tick}`);
  return (
    <Loadable state={state}>
      {(view) => <Screen view={view} {...props} refresh={() => { setTick((t) => t + 1); props.onQuestionsChanged?.(); }} />}
    </Loadable>
  );
}
