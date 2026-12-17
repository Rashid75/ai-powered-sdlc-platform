import Button from '@mui/material/Button';
import Chip from '@mui/material/Chip';
import Divider from '@mui/material/Divider';
import FormControlLabel from '@mui/material/FormControlLabel';
import Grid from '@mui/material/Grid';
import MenuItem from '@mui/material/MenuItem';
import Radio from '@mui/material/Radio';
import RadioGroup from '@mui/material/RadioGroup';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import { useState } from 'react';
import { useSearchParams } from 'react-router';

import { endpoints } from '../../../shared/api/endpoints';
import type { Question } from '../../../shared/api/types';
import { useApi } from '../../../shared/api/useApi';
import { ActionError, Empty, Section, StatusChip } from '../../../shared/ui/common';
import { humanize } from '../../../shared/ui/format';
import { useAction } from '../../../shared/ui/useAction';
import { useSession } from '../../session/useSession';
import type { TabProps } from '../shared';
import { ComingLater, Facts } from './parts';

function AnswerForm({ q, reqId, onDone }: { q: Question; reqId: string; onDone: () => void }) {
  const [option, setOption] = useState('');
  const [body, setBody] = useState('');
  const action = useAction();
  const options = q.options ?? [];
  return (
    <Section title="Your answer">
      {options.length > 0 && (
        <RadioGroup value={option} onChange={(e) => setOption(e.target.value)} aria-label="Answer options">
          {options.map((o) => <FormControlLabel key={o} value={o} control={<Radio />} label={o} />)}
        </RadioGroup>
      )}
      <TextField fullWidth multiline minRows={3} label={options.length ? 'Details' : 'Answer'} value={body}
        onChange={(e) => setBody(e.target.value)} sx={{ mt: 1 }} />
      <ActionError error={action.error} />
      <Stack direction="row" spacing={1} sx={{ mt: 1.5 }}>
        <ComingLater label="Attach evidence" />
        <Button variant="contained" sx={{ ml: 'auto' }} disabled={action.busy || body.trim().length === 0}
          onClick={() => void action.run(() => endpoints.answer(reqId, q.id, body.trim(), option), () => { setBody(''); setOption(''); onDone(); })}>
          Submit answer
        </Button>
      </Stack>
    </Section>
  );
}

function Discussion({ q, reqId }: { q: Question; reqId: string }) {
  const [tick, setTick] = useState(0);
  const comments = useApi(() => endpoints.comments(reqId, 'question', q.id), `${q.id}|${tick}`);
  const [body, setBody] = useState('');
  const action = useAction();
  const rows = (comments.data ?? []).filter((c) => !c.deleted_at);
  return (
    <Section title={`Discussion · ${rows.length}`}>
      <Stack spacing={1} sx={{ mb: 1 }}>
        {rows.length === 0 ? <Empty>No comments yet.</Empty> : rows.map((c) => (
          <div key={c.id}>
            <Typography variant="body2"><strong>{c.author_name ?? 'Someone'}</strong> · {new Date(c.created_at).toLocaleString()}</Typography>
            <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>{c.body}</Typography>
          </div>
        ))}
      </Stack>
      <Stack direction="row" spacing={1}>
        <TextField size="small" fullWidth label="Add a comment" value={body} onChange={(e) => setBody(e.target.value)} />
        <Button disabled={action.busy || !body.trim()}
          onClick={() => void action.run(
            () => endpoints.addComment(reqId, { entity_type: 'question', entity_id: q.id, body: body.trim() }),
            () => { setBody(''); setTick((t) => t + 1); },
          )}>
          Reply
        </Button>
      </Stack>
      <ActionError error={action.error} />
    </Section>
  );
}

function Manage({ q, req, onDone }: { q: Question; req: TabProps['req']; onDone: () => void }) {
  const members = useApi(() => endpoints.members(req.project_id), req.project_id);
  const [owner, setOwner] = useState(q.owner_id ?? '');
  const action = useAction();
  const extend = () => {
    const base = q.due_date ? new Date(q.due_date) : new Date();
    base.setDate(base.getDate() + 3);
    return endpoints.updateQuestion(req.id, q.id, { due_date: base.toISOString().slice(0, 10) });
  };
  return (
    <Stack spacing={1} sx={{ mt: 2 }}>
      <TextField select size="small" label="Reassign to" value={owner} onChange={(e) => setOwner(e.target.value)}>
        {(members.data ?? []).map((m) => <MenuItem key={m.user_id} value={m.user_id}>{m.display_name}</MenuItem>)}
      </TextField>
      <Stack direction="row" spacing={1}>
        <Button size="small" variant="outlined" disabled={action.busy || !owner || owner === q.owner_id}
          onClick={() => void action.run(() => endpoints.updateQuestion(req.id, q.id, { owner_id: owner }), onDone)}>
          Reassign
        </Button>
        <Button size="small" disabled={action.busy || q.status !== 'open'} onClick={() => void action.run(extend, onDone)}>
          Give 3 more days
        </Button>
      </Stack>
      <ActionError error={action.error} />
    </Stack>
  );
}

/** Mock 10: one question, why it is asked, the answer form, history and discussion. The analyst
 * confirms an answer (a person, never the AI) before it is used. */
export function QuestionPage({ question: q, req, can, refresh }: { question: Question; refresh: () => void } & TabProps) {
  const [, setParams] = useSearchParams();
  const { me } = useSession();
  const action = useAction();
  const manage = can('stakeholder.manage') && !req.is_locked;
  const canAnswer = ['open', 'answered'].includes(q.status) && (q.owner_id === me?.user.id || manage);
  return (
    <Stack spacing={2}>
      <Button sx={{ alignSelf: 'flex-start' }} onClick={() => setParams({ tab: 'discovery' })}>← Back to board</Button>
      <Grid container spacing={2}>
        <Grid size={{ xs: 12, md: 8 }}>
          <Stack spacing={2}>
            <Section title={`${q.key} · ${q.text}`}>
              <Stack direction="row" sx={{ gap: 0.5, flexWrap: 'wrap', mb: 1 }}>
                <StatusChip value={q.status} />
                <Chip size="small" variant="outlined" label={q.is_mandatory ? 'Mandatory' : 'Optional'} />
                {q.section && <Chip size="small" variant="outlined" label={humanize(q.section)} />}
                {q.origin === 'ai' && <Chip size="small" color="secondary" variant="outlined" label="Drafted by AI, sent by a person" />}
                {q.is_overdue && <Chip size="small" color="error" label="Overdue" />}
              </Stack>
              <Typography variant="body2" color="text.secondary"><strong>Why we ask:</strong> {q.rationale ?? 'Needed to complete the requirement.'}</Typography>
            </Section>
            {canAnswer && <AnswerForm q={q} reqId={req.id} onDone={refresh} />}
            <Section title={`Answers · ${q.answers.length}`}>
              {q.answers.length === 0 ? <Empty>No answers yet.</Empty> : (
                <Stack spacing={1.5} divider={<Divider flexItem />}>
                  {q.answers.map((a) => (
                    <div key={a.id}>
                      <Stack direction="row" sx={{ alignItems: 'center', gap: 1 }}>
                        <Typography variant="body2" sx={{ fontWeight: 600, flexGrow: 1 }}>
                          {a.author_name ?? 'Someone'} · {new Date(a.created_at).toLocaleString()}
                        </Typography>
                        {a.is_accepted && <Chip size="small" color="success" label="Confirmed" />}
                        {manage && q.status === 'answered' && !a.is_accepted && (
                          <Button size="small" variant="outlined" disabled={action.busy}
                            onClick={() => void action.run(() => endpoints.confirmAnswer(req.id, q.id, a.id), refresh)}>
                            Confirm answer
                          </Button>
                        )}
                      </Stack>
                      {a.selected_option && <Typography variant="body2"><strong>{a.selected_option}</strong></Typography>}
                      <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>{a.body}</Typography>
                    </div>
                  ))}
                </Stack>
              )}
              {manage && q.status === 'confirmed' && (
                <Button size="small" sx={{ mt: 1 }} disabled={action.busy}
                  onClick={() => void action.run(() => endpoints.reopenQuestion(req.id, q.id), refresh)}>
                  Reopen question
                </Button>
              )}
              <ActionError error={action.error} />
            </Section>
            <Discussion q={q} reqId={req.id} />
          </Stack>
        </Grid>
        <Grid size={{ xs: 12, md: 4 }}>
          <Section title="Details">
            <Facts rows={[
              ['Assigned to', q.owner_name ?? 'Unassigned'],
              ['Suggested role', q.suggested_role ? humanize(q.suggested_role) : '—'],
              ['Due', q.due_date ?? '—'],
              ['Requirement', `${req.key} · ${req.title}`],
              ['Reminders', String(q.reminder_count ?? 0)],
            ]} />
            {manage && <Manage q={q} req={req} onDone={refresh} />}
          </Section>
        </Grid>
      </Grid>
    </Stack>
  );
}
