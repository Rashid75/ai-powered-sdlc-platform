import Cancel from '@mui/icons-material/Cancel';
import CheckCircle from '@mui/icons-material/CheckCircle';
import Alert from '@mui/material/Alert';
import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import Grid from '@mui/material/Grid';
import List from '@mui/material/List';
import ListItem from '@mui/material/ListItem';
import ListItemIcon from '@mui/material/ListItemIcon';
import ListItemText from '@mui/material/ListItemText';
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

import { endpoints } from '../../../shared/api/endpoints';
import type { Gate, Review } from '../../../shared/api/types';
import { useApi } from '../../../shared/api/useApi';
import { ActionError, Empty, Loadable, Section, StatusChip } from '../../../shared/ui/common';
import { humanize } from '../../../shared/ui/format';
import { useAction } from '../../../shared/ui/useAction';
import { useSession } from '../../session/useSession';
import type { TabProps } from '../shared';
import { StageFooter } from './parts';

/** Where to fix each failing gate check. */
const FIX: Record<string, string> = {
  questions: 'discovery',
  conflicts: 'consolidate',
  stakeholders: 'stakeholders',
  confirmed: 'generate',
  stories: 'generate',
  criteria: 'generate',
  quality: 'generate',
  changes: 'generate',
  reviews: 'validate',
};

function SignOff({ review, reqId, onDone }: { review: Review; reqId: string; onDone: () => void }) {
  const { mfa } = useSession();
  const [comment, setComment] = useState('');
  const [confirmReject, setConfirmReject] = useState(false);
  const action = useAction();
  const decide = (decision: string) =>
    void action.run(() => endpoints.decide(reqId, review.id, decision, comment.trim() || undefined), onDone);
  return (
    <Section title="Your sign-off">
      <Typography variant="body2" gutterBottom>
        Signing as <strong>{humanize(review.role)}</strong> for v{review.version_label}. Approving records your identity,
        MFA status and the content hash of exactly this version.
      </Typography>
      {!mfa && <Alert severity="warning" sx={{ mb: 1 }}>Approval requires multi-factor authentication.</Alert>}
      <TextField size="small" fullWidth multiline minRows={4} maxRows={12} label="Comment (required to request changes or reject)" value={comment}
        helperText="Put each change on its own line: each becomes a checklist item for the editor."
        onChange={(e) => setComment(e.target.value)} sx={{ my: 1 }} />
      <ActionError error={action.error} />
      <Stack direction="row" spacing={1}>
        <Button variant="contained" color="success" disabled={action.busy || !mfa} onClick={() => decide('approved')}>Approve</Button>
        <Button variant="outlined" disabled={action.busy} onClick={() => decide('changes_requested')}>Request changes</Button>
        <Button color="error" disabled={action.busy} onClick={() => setConfirmReject(true)}>Reject</Button>
      </Stack>
      <Dialog open={confirmReject} onClose={() => setConfirmReject(false)} maxWidth="xs" fullWidth>
        <DialogTitle>Reject v{review.version_label} permanently?</DialogTitle>
        <DialogContent>
          <Typography variant="body2" gutterBottom>
            Rejecting closes this requirement for good: nobody can edit it, start a change or sign it off again.
            If it only needs fixing, use Request changes instead.
          </Typography>
          {comment.trim()
            ? <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap', mt: 1 }}><strong>Reason:</strong> {comment.trim()}</Typography>
            : <Alert severity="warning" sx={{ mt: 1 }}>Write the reason in the comment box first; everyone will see it.</Alert>}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setConfirmReject(false)}>Cancel</Button>
          <Button color="error" variant="contained" disabled={!comment.trim() || action.busy}
            onClick={() => { setConfirmReject(false); decide('rejected'); }}>
            Reject permanently
          </Button>
        </DialogActions>
      </Dialog>
    </Section>
  );
}

function Screen({ gate, reviews, refresh, ...props }: { gate: Gate; reviews: Review[]; refresh: () => void } & TabProps) {
  const { req, can, onChanged } = props;
  const { me } = useSession();
  const navigate = useNavigate();
  const action = useAction();
  const signoffs = reviews.filter((r) => r.kind !== 'review');
  const mine = signoffs.find((r) => r.decision === 'pending' && r.reviewer_id === me?.user.id);
  const awaiting = req.status === 'in_review' && req.stage === 'approval';
  const editable = can('requirement.edit') && !req.is_locked && !['in_review', 'approved', 'rejected'].includes(req.status);
  const failing = gate.checks.filter((c) => !c.passed);
  const done = () => { refresh(); onChanged(); };
  return (
    <Stack spacing={2}>
      {req.status === 'approved' && (
        <Alert severity="success" action={<Button onClick={() => navigate('?tab=handoff')}>Go to handoff</Button>}>
          v{req.current_version_label} is approved and locked as the baseline.
        </Alert>
      )}
      <Grid container spacing={2}>
        <Grid size={{ xs: 12, md: 7 }}>
          <Section title="Approval gate">
            {req.status === 'approved' ? (
              <Typography variant="body2" color="text.secondary">
                Every check passed when v{req.current_version_label} was signed off. The checks run again on the next version if you start a change.
              </Typography>
            ) : (
            <List dense disablePadding aria-label="Gate checks">
              {gate.checks.map((c) => (
                <ListItem key={c.key} disableGutters secondaryAction={!c.passed && FIX[c.key] && (
                  <Button size="small" onClick={() => navigate(`?tab=${FIX[c.key]}`)}>Fix</Button>
                )}>
                  <ListItemIcon sx={{ minWidth: 32 }}>
                    {c.passed ? <CheckCircle color="success" fontSize="small" /> : <Cancel color="error" fontSize="small" />}
                  </ListItemIcon>
                  <ListItemText primary={c.label} secondary={c.detail} />
                </ListItem>
              ))}
            </List>
            )}
          </Section>
        </Grid>
        <Grid size={{ xs: 12, md: 5 }}>
          <Stack spacing={2}>
            {mine && awaiting && <SignOff review={mine} reqId={req.id} onDone={done} />}
            <Section title="Sign-offs">
              <Typography variant="body2" gutterBottom>
                Required: {gate.approval_roles.map((r) => `${humanize(r)}${gate.signed_roles.includes(r) ? ' ✓' : ''}`).join(', ')}
              </Typography>
              {!awaiting && req.status !== 'approved' && (
                failing.length > 0
                  ? <Alert severity="warning">Blocked: {failing.length} check{failing.length === 1 ? '' : 's'} to fix before sign-off can be requested.</Alert>
                  : <Alert severity="info">Ready. Request sign-off to notify the approvers.</Alert>
              )}
              <ActionError error={action.error} />
            </Section>
          </Stack>
        </Grid>
      </Grid>
      <Section title="Sign-off history">
        {signoffs.length === 0 ? <Empty>No sign-offs yet.</Empty> : (
          <Table size="small">
            <TableHead><TableRow><TableCell>Version</TableCell><TableCell>Role</TableCell><TableCell>Approver</TableCell><TableCell>Decision</TableCell><TableCell>MFA</TableCell><TableCell>Comment</TableCell><TableCell>When</TableCell></TableRow></TableHead>
            <TableBody>
              {signoffs.map((r) => (
                <TableRow key={r.id}>
                  <TableCell>v{r.version_label}</TableCell>
                  <TableCell>{humanize(r.role)}</TableCell>
                  <TableCell>{r.reviewer_name}</TableCell>
                  <TableCell><StatusChip value={r.decision} /></TableCell>
                  <TableCell>{r.decided_at ? (r.mfa_verified ? 'Yes' : 'No') : ''}</TableCell>
                  <TableCell sx={{ whiteSpace: 'pre-wrap' }}>{r.comment}</TableCell>
                  <TableCell>{r.decided_at ? new Date(r.decided_at).toLocaleString() : ''}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Section>
      <StageFooter summary={awaiting ? 'Waiting for sign-off.' : undefined}>
        <Button onClick={() => navigate('?tab=validate')}>Back</Button>
        {editable && (
          <Button variant="contained" disabled={!gate.ready || action.busy}
            onClick={() => void action.run(() => endpoints.submit(req.id), done)}>
            Request sign-off
          </Button>
        )}
      </StageFooter>
    </Stack>
  );
}

/** Stage 8 (mock 20): the approval gate, then MFA sign-off by the template's approval roles. */
export function ApproveScreen(props: TabProps) {
  const [tick, setTick] = useState(0);
  const id = props.req.id;
  const state = useApi(async () => {
    const [gate, reviews] = await Promise.all([endpoints.gate(id), endpoints.reviews(id)]);
    return { gate, reviews };
  }, `${id}|${tick}`);
  return (
    <Loadable state={state}>
      {(d) => <Screen {...d} refresh={() => setTick((t) => t + 1)} {...props} />}
    </Loadable>
  );
}
