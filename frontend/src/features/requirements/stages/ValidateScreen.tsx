import Alert from '@mui/material/Alert';
import Button from '@mui/material/Button';
import Checkbox from '@mui/material/Checkbox';
import Chip from '@mui/material/Chip';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import FormControlLabel from '@mui/material/FormControlLabel';
import Grid from '@mui/material/Grid';
import List from '@mui/material/List';
import ListItem from '@mui/material/ListItem';
import ListItemText from '@mui/material/ListItemText';
import MenuItem from '@mui/material/MenuItem';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import { useState } from 'react';
import { useNavigate } from 'react-router';

import { endpoints } from '../../../shared/api/endpoints';
import type { Item, Member, Review } from '../../../shared/api/types';
import { useApi } from '../../../shared/api/useApi';
import { ActionError, Empty, Loadable, Section, StatusChip } from '../../../shared/ui/common';
import { humanize } from '../../../shared/ui/format';
import { useAction } from '../../../shared/ui/useAction';
import { useSession } from '../../session/useSession';
import { checklistFor, type TabProps } from '../shared';
import { StageFooter } from './parts';
import { RequestedChanges } from './RequestedChanges';

const ISSUE_TYPES: [string, string][] = [
  ['missing_requirement', 'Missing requirement'],
  ['unclear_rule', 'Unclear rule'],
  ['conflict', 'Conflicts with another requirement'],
  ['other', 'Other'],
];

/** Mock 19: the reviewer reports something that needs a stakeholder decision, not a text edit.
 * One question goes to the chosen person and the requirement returns to discovery. */
function SendBack({ review, req, members, onDone }: { review: Review; req: TabProps['req']; members: Member[]; onDone: () => void }) {
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ issue_type: 'missing_requirement', what: '', question: '', owner_id: '', due_date: '' });
  const action = useAction();
  return (
    <>
      <Button color="warning" onClick={() => setOpen(true)}>Report missing requirement</Button>
      <Dialog open={open} onClose={() => setOpen(false)} fullWidth maxWidth="sm">
        <DialogTitle>Send back to clarification</DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ mt: 1 }}>
            <Typography variant="body2" color="text.secondary">
              Use this when the answer needs a stakeholder decision: one question goes to the person you choose, and the
              requirement returns to Elicitation. If the text only needs correcting, use Request changes instead.
            </Typography>
            <TextField select label="Issue type" value={f.issue_type} onChange={(e) => setF({ ...f, issue_type: e.target.value })}>
              {ISSUE_TYPES.map(([k, l]) => <MenuItem key={k} value={k}>{l}</MenuItem>)}
            </TextField>
            <TextField label="What is missing" multiline minRows={2} value={f.what} onChange={(e) => setF({ ...f, what: e.target.value })} />
            <TextField label="Suggested question" multiline minRows={2} value={f.question} onChange={(e) => setF({ ...f, question: e.target.value })} />
            <TextField select label="Ask" value={f.owner_id} onChange={(e) => setF({ ...f, owner_id: e.target.value })}>
              {members.map((m) => <MenuItem key={m.user_id} value={m.user_id}>{m.display_name} · {m.project_roles.map(humanize).join(', ')}</MenuItem>)}
            </TextField>
            <TextField type="date" label="Respond by" value={f.due_date} onChange={(e) => setF({ ...f, due_date: e.target.value })}
              slotProps={{ inputLabel: { shrink: true } }} />
            <ActionError error={action.error} />
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setOpen(false)}>Cancel</Button>
          <Button variant="contained" disabled={action.busy || f.what.trim().length < 3 || f.question.trim().length < 5 || !f.owner_id}
            onClick={() => void action.run(
              () => endpoints.reportMissing(req.id, review.id, { ...f, due_date: f.due_date || undefined }),
              () => { setOpen(false); onDone(); },
            )}>
            Send back
          </Button>
        </DialogActions>
      </Dialog>
    </>
  );
}

function MyReview({ mine, req, members, onDone }: { mine: [Review, ...Review[]]; req: TabProps['req']; members: Member[]; onDone: () => void }) {
  const [reviewId, setReviewId] = useState(mine[0].id);
  const review = mine.find((r) => r.id === reviewId) ?? mine[0];
  const items = checklistFor(review.role);
  const [ticked, setTicked] = useState<string[]>([]);
  const [comment, setComment] = useState('');
  const action = useAction();
  const decide = (decision: string) =>
    void action.run(() => endpoints.decide(req.id, review.id, decision, comment.trim() || undefined, ticked), onDone);
  return (
    <Section title="Your review" action={mine.length > 1 && (
      <TextField select size="small" label="Reviewing as" value={review.id} onChange={(e) => { setReviewId(e.target.value); setTicked([]); }}>
        {mine.map((r) => <MenuItem key={r.id} value={r.id}>{humanize(r.role)}</MenuItem>)}
      </TextField>
    )}>
      <Typography variant="body2" color="text.secondary" gutterBottom>
        Reviewing v{review.version_label} as <strong>{humanize(review.role)}</strong>. This checks the content; signing off is a separate step.
      </Typography>
      <Stack>
        {items.map((c) => (
          <FormControlLabel key={c} label={c} control={
            <Checkbox checked={ticked.includes(c)}
              onChange={(e) => setTicked(e.target.checked ? [...ticked, c] : ticked.filter((x) => x !== c))} />
          } />
        ))}
      </Stack>
      <TextField fullWidth size="small" multiline minRows={4} maxRows={12} label="Comment (required to request changes)" value={comment}
        helperText="Put each change on its own line: each becomes a checklist item for the requirement's owner."
        onChange={(e) => setComment(e.target.value)} sx={{ my: 1 }} />
      <ActionError error={action.error} />
      <Stack direction="row" spacing={1} sx={{ flexWrap: 'wrap' }}>
        <Button variant="contained" color="success" disabled={action.busy || ticked.length < items.length} onClick={() => decide('approved')}>
          Approve from {humanize(review.role)}
        </Button>
        <Button variant="outlined" disabled={action.busy || !comment.trim()} onClick={() => decide('changes_requested')}>Request changes</Button>
        <SendBack review={review} req={req} members={members} onDone={onDone} />
      </Stack>
      <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
        <strong>Request changes</strong>: what is written needs correcting; the owner fixes it.{' '}
        <strong>Report missing requirement</strong>: something was never decided; a person is asked first.
      </Typography>
      {ticked.length < items.length && (
        <Typography variant="caption" color="text.secondary">Tick every checklist item to approve.</Typography>
      )}
    </Section>
  );
}

function Screen({ reviews, items, members, refresh, ...props }: {
  reviews: Review[]; items: Item[]; members: Member[]; refresh: () => void;
} & TabProps) {
  const { req, onChanged } = props;
  const { me } = useSession();
  const navigate = useNavigate();
  const round = reviews.filter((r) => r.kind === 'review' && r.version_label === req.current_version_label && r.decision !== 'cancelled');
  const latest = new Map<string, Review>();
  // Each reviewer's newest review counts (the API lists newest first; sort so order never matters).
  for (const r of [...round].sort((a, b) => (a.created_at ?? '').localeCompare(b.created_at ?? ''))) latest.set(r.reviewer_id, r);
  const rows = [...latest.values()];
  const mine = rows.filter((r) => r.reviewer_id === me?.user.id && r.decision === 'pending');
  const approved = rows.filter((r) => r.decision === 'approved').length;
  const done = () => { refresh(); onChanged(); };
  const stories = items.filter((i) => i.item_type === 'user_story');
  return (
    <Stack spacing={2}>
      {rows.length === 0 && (
        <Alert severity="info" action={<Button onClick={() => navigate('?tab=generate')}>Go to Generate</Button>}>
          Not sent for review yet. Use “Send for review” on the Generate screen.
        </Alert>
      )}
      <Section title="Reviewers">
        {rows.length === 0 ? <Empty>No reviewers yet.</Empty> : (
          <Stack direction="row" sx={{ gap: 1, flexWrap: 'wrap' }}>
            {rows.map((r) => (
              <Chip key={r.id} variant="outlined"
                color={r.decision === 'approved' ? 'success' : r.decision === 'pending' ? 'default' : 'warning'}
                label={`${humanize(r.role)} · ${r.reviewer_name ?? ''} · ${humanize(r.decision)}`} />
            ))}
          </Stack>
        )}
        {rows.filter((r) => r.comment).map((r) => (
          <Typography key={r.id} variant="body2" sx={{ mt: 1, whiteSpace: 'pre-wrap' }}><strong>{humanize(r.role)}:</strong> {r.comment}</Typography>
        ))}
      </Section>
      <RequestedChanges req={req} can={props.can} />
      <Grid container spacing={2}>
        <Grid size={{ xs: 12, md: mine.length ? 7 : 12 }}>
          <Section title={`What is being reviewed · v${req.current_version_label}`}>
            {stories.length === 0 ? <Empty>No stories.</Empty> : (
              <List dense disablePadding>
                {stories.map((s) => (
                  <ListItem key={s.id} divider secondaryAction={<StatusChip value={s.confirmation_state} />}>
                    <ListItemText primary={`${s.key} · ${s.title}`}
                      secondary={`${items.filter((i) => i.item_type === 'acceptance_criterion' && i.parent_id === s.id).length} acceptance criteria`} />
                  </ListItem>
                ))}
              </List>
            )}
            <Typography variant="caption" color="text.secondary">
              {items.length} items in total. Open “All requirement items” in More for the full text.
            </Typography>
          </Section>
        </Grid>
        {mine[0] && (
          <Grid size={{ xs: 12, md: 5 }}>
            <MyReview key={mine.map((r) => r.id).join()} mine={[mine[0], ...mine.slice(1)]} req={req} members={members} onDone={done} />
          </Grid>
        )}
      </Grid>
      <StageFooter summary={rows.length ? `${approved} of ${rows.length} reviews approved` : undefined}>
        <Button onClick={() => navigate('?tab=generate')}>Back</Button>
        <Button variant="contained" disabled={rows.length === 0 || approved < rows.length} onClick={() => navigate('?tab=approve')}>
          Go to approval
        </Button>
      </StageFooter>
    </Stack>
  );
}

/** Stage 7 (mocks 18–19): kept approvers and QA review the frozen draft before sign-off. */
export function ValidateScreen(props: TabProps) {
  const [tick, setTick] = useState(0);
  const id = props.req.id;
  const state = useApi(async () => {
    const [reviews, items, members] = await Promise.all([
      endpoints.reviews(id), endpoints.items(id), endpoints.members(props.req.project_id),
    ]);
    return { reviews, items, members };
  }, `${id}|${tick}`);
  return (
    <Loadable state={state}>
      {(d) => <Screen {...d} refresh={() => setTick((t) => t + 1)} {...props} />}
    </Loadable>
  );
}
