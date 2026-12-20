import Alert from '@mui/material/Alert';
import Button from '@mui/material/Button';
import Card from '@mui/material/Card';
import CardContent from '@mui/material/CardContent';
import CircularProgress from '@mui/material/CircularProgress';
import FormControlLabel from '@mui/material/FormControlLabel';
import Grid from '@mui/material/Grid';
import LinearProgress from '@mui/material/LinearProgress';
import MenuItem from '@mui/material/MenuItem';
import Radio from '@mui/material/Radio';
import RadioGroup from '@mui/material/RadioGroup';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import { useState } from 'react';

import { endpoints } from '../../../shared/api/endpoints';
import type { AgentRun, Conflict, Member, Question, Requirement } from '../../../shared/api/types';
import { ActionError, Section } from '../../../shared/ui/common';
import { humanize } from '../../../shared/ui/format';
import { useAction } from '../../../shared/ui/useAction';
import { runAgentToEnd } from '../shared';

interface CardProps {
  warning: Conflict;
  req: Requirement;
  members: Member[];
  questions: Question[];
  canAct: boolean;
  onDone: () => void;
}

/** Close a warning that does not matter. The reason is kept. */
function Dismiss({ warning, req, onDone }: Pick<CardProps, 'warning' | 'req' | 'onDone'>) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState('');
  const action = useAction();
  if (!open) return <Button onClick={() => setOpen(true)}>Dismiss</Button>;
  return (
    <Stack spacing={1} sx={{ width: '100%' }}>
      <TextField size="small" label="Why does this not matter?" value={reason} multiline minRows={2} autoFocus
        onChange={(e) => setReason(e.target.value)} />
      <ActionError error={action.error} />
      <Stack direction="row" spacing={1}>
        <Button onClick={() => setOpen(false)}>Keep it</Button>
        <Button variant="outlined" disabled={action.busy || reason.trim().length < 3}
          onClick={() => void action.run(() => endpoints.dismissConflict(req.id, warning.id, reason.trim()), onDone)}>
          Dismiss with this reason
        </Button>
      </Stack>
    </Stack>
  );
}

const OTHER = 'other';

/** Two (or more) answers that cannot all be true; a person records the decision and why. */
function ConflictCard({ warning, req, members, canAct, onDone }: CardProps) {
  const [choice, setChoice] = useState('');
  const [other, setOther] = useState('');
  const [rationale, setRationale] = useState('');
  const action = useAction();
  const who = (p: Conflict['positions'][number]) => {
    const name = members.find((m) => m.user_id === p.user_id)?.display_name ?? 'Stakeholder';
    return p.question_key ? `${p.question_key} · ${name}` : name;
  };
  const decision = choice === OTHER ? other.trim() : choice && warning.positions[Number(choice)]?.position;
  return (
    <Card variant="outlined">
      <CardContent>
        <Typography variant="overline">{warning.origin === 'ai' ? 'Possible conflict' : 'Conflict'}</Typography>
        <Typography variant="h3" component="h3" gutterBottom>{warning.title}</Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>{warning.description}</Typography>
        <Grid container spacing={1.5}>
          {warning.positions.map((p, i) => (
            <Grid key={i} size={{ xs: 12, md: 6 }}>
              <Card variant="outlined" sx={{ bgcolor: '#F8FAFC', height: '100%' }}>
                <CardContent>
                  <Typography variant="body2" sx={{ fontWeight: 600 }}>{who(p)}</Typography>
                  <Typography variant="body2">{p.position}</Typography>
                </CardContent>
              </Card>
            </Grid>
          ))}
        </Grid>
        {canAct && (
          <Stack spacing={1} sx={{ mt: 2 }}>
            <RadioGroup value={choice} onChange={(e) => setChoice(e.target.value)} aria-label="Resolution">
              {warning.positions.map((p, i) => (
                <FormControlLabel key={i} value={String(i)} control={<Radio />} label={`Use ${who(p)}`} />
              ))}
              <FormControlLabel value={OTHER} control={<Radio />} label="Decide something else" />
            </RadioGroup>
            {choice === OTHER && (
              <TextField size="small" label="Decision" value={other} onChange={(e) => setOther(e.target.value)}
                multiline minRows={2} />
            )}
            <TextField size="small" label="Rationale (kept in the decision log)" value={rationale}
              onChange={(e) => setRationale(e.target.value)} multiline minRows={2} />
            <ActionError error={action.error} />
            <Stack direction="row" spacing={1} useFlexGap sx={{ flexWrap: 'wrap' }}>
              <Button variant="contained" disabled={action.busy || !decision || rationale.trim().length < 3}
                onClick={() => void action.run(() => endpoints.recordDecision(req.id, {
                  title: warning.title.slice(0, 200),
                  decision,
                  rationale: rationale.trim(),
                  conflict_id: warning.id,
                  question_ids: warning.question_ids,
                }), onDone)}>
                Record decision
              </Button>
              <Dismiss warning={warning} req={req} onDone={onDone} />
            </Stack>
          </Stack>
        )}
      </CardContent>
    </Card>
  );
}

/** A confirmed answer that puts a decision off; a follow-up question settles it. */
function UndecidedCard({ warning, req, members, questions, canAct, onDone }: CardProps) {
  const source = questions.find((q) => warning.question_ids.includes(q.id));
  const [text, setText] = useState(warning.suggested_question ?? '');
  const [owner, setOwner] = useState(source?.owner_id ?? '');
  const action = useAction();
  return (
    <Card variant="outlined">
      <CardContent>
        <Typography variant="overline">Undecided{source ? ` · ${source.key}` : ''}</Typography>
        <Typography variant="h3" component="h3" gutterBottom>{warning.title}</Typography>
        <Typography variant="body2" color="text.secondary">{warning.description}</Typography>
        {canAct && (
          <Stack spacing={1.5} sx={{ mt: 2 }}>
            <TextField size="small" label="Follow-up question" value={text} multiline minRows={2}
              onChange={(e) => setText(e.target.value)} />
            <TextField select size="small" label="Who should answer" value={members.some((m) => m.user_id === owner) ? owner : ''}
              onChange={(e) => setOwner(e.target.value)}
              helperText="It must be confirmed like the other questions before the spec can be generated.">
              {members.map((m) => (
                <MenuItem key={m.user_id} value={m.user_id}>
                  {m.display_name} · {m.project_roles.map(humanize).join(', ')}
                </MenuItem>
              ))}
            </TextField>
            <ActionError error={action.error} />
            <Stack direction="row" spacing={1} useFlexGap sx={{ flexWrap: 'wrap' }}>
              <Button variant="contained" disabled={action.busy || text.trim().length < 5 || !owner}
                onClick={() => void action.run(
                  () => endpoints.askFollowUp(req.id, warning.id, { text: text.trim(), owner_id: owner }), onDone)}>
                Send question
              </Button>
              <Dismiss warning={warning} req={req} onDone={onDone} />
            </Stack>
          </Stack>
        )}
      </CardContent>
    </Card>
  );
}

/** The Answer Checker: compares the confirmed answers before the specification is written. */
export function AnswerCheck({ req, warnings, questions, members, runs, canRun, canAct, onDone }: {
  req: Requirement; warnings: Conflict[]; questions: Question[]; members: Member[]; runs: AgentRun[];
  canRun: boolean; canAct: boolean; onDone: () => void;
}) {
  const action = useAction();
  const unresolved = questions.filter((q) => ['draft', 'open', 'answered'].includes(q.status)).length;
  const confirmed = questions.filter((q) => q.status === 'confirmed');
  const last = runs.filter((r) => r.agent_key === 'answer_checker' && r.status === 'succeeded')
    .sort((a, b) => b.created_at.localeCompare(a.created_at))[0];
  const stale = last && confirmed.some((q) => q.final_confirmed_at && Date.parse(q.final_confirmed_at) > Date.parse(last.created_at));
  const open = warnings.filter((w) => w.status === 'open');
  const settled = warnings.filter((w) => w.status !== 'open');
  return (
    <Section title={open.length > 0 ? `Answer check · ${open.length} to review` : 'Answer check'}>
      <Stack spacing={2}>
        <Stack direction="row" spacing={2} sx={{ alignItems: 'center' }}>
          <Typography variant="body2" color="text.secondary" sx={{ flexGrow: 1 }}>
            {last
              ? `Last checked ${new Date(last.created_at).toLocaleString()}. ${open.length > 0 ? 'Each one is a warning for a person to settle.' : 'Nothing left to review.'}`
              : 'AI compares all the confirmed answers and points out contradictions and decisions nobody has made yet.'}
          </Typography>
          {canRun && (
            <Button variant="outlined" disabled={action.busy || unresolved > 0 || confirmed.length === 0} sx={{ flexShrink: 0 }}
              startIcon={action.busy ? <CircularProgress size={16} color="inherit" /> : undefined}
              onClick={() => void action.run(() => runAgentToEnd(req.id, 'answer_checker', 'Checking the answers failed'), onDone)}>
              {action.busy ? 'Checking…' : last ? 'Check again' : 'Check answers'}
            </Button>
          )}
        </Stack>
        {action.busy && <LinearProgress aria-label="AI is checking the answers" />}
        {canRun && unresolved > 0 && (
          <Typography variant="body2" color="text.secondary">Available once every question is confirmed ({unresolved} left).</Typography>
        )}
        {stale && unresolved === 0 && <Alert severity="info">An answer was confirmed after the last check. Check again to include it.</Alert>}
        {last?.provider_kind === 'local_heuristic' && (
          <Alert severity="warning">This check ran offline: it only looked for undecided wording, not for contradictions.</Alert>
        )}
        <ActionError error={action.error} />
        {open.map((w) => {
          const Kind = w.kind === 'undecided' ? UndecidedCard : ConflictCard;
          return <Kind key={w.id} warning={w} req={req} members={members} questions={questions} canAct={canAct} onDone={onDone} />;
        })}
        {settled.length > 0 && (
          <div>
            <Typography variant="body2" sx={{ fontWeight: 600 }}>Settled</Typography>
            {settled.map((w) => (
              <Typography key={w.id} variant="body2" color="text.secondary">
                {w.title} · {w.status === 'dismissed' ? 'Dismissed' : w.kind === 'undecided' ? 'Follow-up sent' : 'Decided'}
                {w.resolution_note ? `: ${w.resolution_note}` : ''}
              </Typography>
            ))}
          </div>
        )}
      </Stack>
    </Section>
  );
}
