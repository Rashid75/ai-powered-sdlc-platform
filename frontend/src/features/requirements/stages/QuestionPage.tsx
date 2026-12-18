import Alert from '@mui/material/Alert';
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
import type { Answer, Question } from '../../../shared/api/types';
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
          Comment
        </Button>
      </Stack>
      <ActionError error={action.error} />
    </Section>
  );
}

/** Replies to one answer: any project member can reply (they cannot answer themselves). */
function AnswerReplies({ answer, reqId }: { answer: Answer; reqId: string }) {
  const [tick, setTick] = useState(0);
  const replies = useApi(() => endpoints.comments(reqId, 'answer', answer.id), `${answer.id}|${tick}`);
  const [body, setBody] = useState('');
  const [open, setOpen] = useState(false);
  const action = useAction();
  const rows = (replies.data ?? []).filter((c) => !c.deleted_at);
  return (
    <Stack spacing={0.5} sx={{ mt: 1, pl: 2, borderLeft: 2, borderColor: 'divider' }}>
      {rows.map((c) => (
        <Typography key={c.id} variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>
          <strong>{c.author_name ?? 'Someone'}</strong>: {c.body}
        </Typography>
      ))}
      {open ? (
        <Stack direction="row" spacing={1}>
          <TextField size="small" fullWidth label={`Reply to ${answer.author_name ?? 'this answer'}`} value={body}
            onChange={(e) => setBody(e.target.value)} />
          <Button disabled={action.busy || !body.trim()}
            onClick={() => void action.run(
              () => endpoints.addComment(reqId, { entity_type: 'answer', entity_id: answer.id, body: body.trim() }),
              () => { setBody(''); setOpen(false); setTick((t) => t + 1); },
            )}>
            Send
          </Button>
        </Stack>
      ) : (
        <Button size="small" sx={{ alignSelf: 'flex-start' }} onClick={() => setOpen(true)}>Reply</Button>
      )}
      <ActionError error={action.error} />
    </Stack>
  );
}

/** Review: the requirement owner asks the AI to draft the final answer from the answers,
 * replies and discussion; reviewers add their input to the draft; the owner confirms the whole
 * question, or reopens it for the assignee when the draft shows it is not good enough. */
function FinalAnswer({ q, req, isOwner, refresh }: { q: Question; req: TabProps['req']; isOwner: boolean; refresh: () => void }) {
  const [text, setText] = useState(q.final_draft ?? '');
  const action = useAction();
  const owner = req.owner_name ?? 'The requirement owner';
  const assignee = q.owner_name ?? 'the assignee';
  const draft = () => void action.run(() => endpoints.draftFinalAnswer(req.id, q.id), refresh);
  const reopen = (
    <Button disabled={action.busy} onClick={() => void action.run(() => endpoints.reopenQuestion(req.id, q.id), refresh)}>
      Reopen for {assignee}
    </Button>
  );
  if (q.final_draft == null) {
    return (
      <Section title="Final answer">
        {isOwner ? (
          <>
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
              {assignee} sent this for review. The AI combines the answers, replies and discussion into one final answer for you to check.
            </Typography>
            <Stack direction="row" spacing={1}>
              <Button variant="contained" disabled={action.busy} onClick={draft}>Draft final answer with AI</Button>
              {reopen}
            </Stack>
          </>
        ) : (
          <Typography variant="body2" color="text.secondary">Waiting for {owner} to ask the AI for a draft of the final answer.</Typography>
        )}
        <ActionError error={action.error} />
      </Section>
    );
  }
  const contradictions = q.final_draft_contradictions ?? [];
  const openPoints = q.final_draft_open_points ?? [];
  const changed = text.trim() !== (q.final_draft ?? '').trim();
  return (
    <Section title="Final answer">
      {contradictions.length > 0 && (
        <Alert severity="error" sx={{ mb: 1.5 }}>
          <strong>The inputs disagree</strong>, so the AI did not combine them:
          <ul style={{ margin: '4px 0 0', paddingLeft: 20 }}>{contradictions.map((c) => <li key={c}>{c}</li>)}</ul>
        </Alert>
      )}
      {openPoints.length > 0 && (
        <Alert severity="warning" sx={{ mb: 1.5 }}>
          <strong>Still open</strong>. If these matter, reopen the question for {assignee}:
          <ul style={{ margin: '4px 0 0', paddingLeft: 20 }}>{openPoints.map((p) => <li key={p}>{p}</li>)}</ul>
        </Alert>
      )}
      <TextField fullWidth multiline minRows={3} label="AI draft" value={text} onChange={(e) => setText(e.target.value)}
        helperText={`Drafted by AI (${q.final_draft_model ?? 'model'}). Add your input by editing it; ${isOwner ? 'you confirm it' : `${owner} confirms it`}, not the AI.`} />
      <ActionError error={action.error} />
      <Stack direction="row" spacing={1} sx={{ mt: 1.5 }}>
        {!isOwner && (
          <Button variant="outlined" disabled={action.busy || !changed || !text.trim()}
            onClick={() => void action.run(() => endpoints.editFinalDraft(req.id, q.id, text.trim()), refresh)}>
            Save my input
          </Button>
        )}
        {isOwner && <Button variant="outlined" disabled={action.busy} onClick={draft}>Draft again with AI</Button>}
        {isOwner && reopen}
        {isOwner && (
          <Button variant="contained" sx={{ ml: 'auto' }} disabled={action.busy || !text.trim()}
            onClick={() => void action.run(() => endpoints.confirmQuestion(req.id, q.id, text.trim()), refresh)}>
            Confirm question
          </Button>
        )}
      </Stack>
    </Section>
  );
}

/** Reassigning: only the requirement's owner, once the question is sent. */
function Reassign({ q, req, onDone }: { q: Question; req: TabProps['req']; onDone: () => void }) {
  const members = useApi(() => endpoints.members(req.project_id), req.project_id);
  const [owner, setOwner] = useState(q.owner_id ?? '');
  const action = useAction();
  return (
    <Stack spacing={1} sx={{ mt: 2 }}>
      <TextField select size="small" label="Reassign to" value={owner} onChange={(e) => setOwner(e.target.value)}>
        {(members.data ?? []).map((m) => <MenuItem key={m.user_id} value={m.user_id}>{m.display_name}</MenuItem>)}
      </TextField>
      <Button size="small" variant="outlined" sx={{ alignSelf: 'flex-start' }} disabled={action.busy || !owner || owner === q.owner_id}
        onClick={() => void action.run(() => endpoints.updateQuestion(req.id, q.id, { owner_id: owner }), onDone)}>
        Reassign
      </Button>
      <ActionError error={action.error} />
    </Stack>
  );
}

/** Mock 10: one question, why it is asked, the answer form, answers with replies and the
 * discussion. The analyst confirms the whole question with one final answer (the AI may draft
 * it; a person edits and confirms it) before it is used. */
export function QuestionPage({ question: q, req, can, refresh }: { question: Question; refresh: () => void } & TabProps) {
  const [, setParams] = useSearchParams();
  const { me } = useSession();
  const action = useAction();
  const manage = can('stakeholder.manage') && !req.is_locked;
  const isOwner = req.owner_id === me?.user.id && !req.is_locked;
  // Only the person the question is assigned to answers; everyone else comments below. The
  // question stays with them until they send it for review.
  const answerable = q.status === 'open';
  const isAssignee = q.owner_id === me?.user.id;
  const canAnswer = answerable && isAssignee;
  // Once sent, only the requirement's owner hands a question to someone else.
  const canReassign = manage && (q.status === 'draft' || req.owner_id === me?.user.id);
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
            {canAnswer && q.answers.length > 0 && (
              <Alert severity="info" action={(
                <Button variant="contained" size="small" disabled={action.busy}
                  onClick={() => void action.run(() => endpoints.sendQuestionForReview(req.id, q.id), refresh)}>
                  Send for review
                </Button>
              )}>
                Done answering? Send it for review: {req.owner_name ?? 'the requirement owner'} then confirms the final answer.
              </Alert>
            )}
            {canAnswer && <ActionError error={action.error} />}
            {isAssignee && q.status === 'answered' && (
              <Alert severity="success">Sent for review. {req.owner_name ?? 'The requirement owner'} confirms the final answer, or reopens it for you.</Alert>
            )}
            {answerable && !canAnswer && (
              <Alert severity="info">
                Only {q.owner_name ?? 'the assigned person'} can answer this question. Add your input in the discussion below
                {canReassign && ', or reassign the question to someone else'}.
              </Alert>
            )}
            <Section title={`Answers · ${q.answers.length}`}>
              {q.answers.length === 0 ? <Empty>No answers yet.</Empty> : (
                <Stack spacing={1.5} divider={<Divider flexItem />}>
                  {q.answers.map((a) => (
                    <div key={a.id}>
                      <Stack direction="row" sx={{ alignItems: 'center', gap: 1 }}>
                        <Typography variant="body2" sx={{ fontWeight: 600, flexGrow: 1 }}>
                          {a.author_name ?? 'Someone'} · {new Date(a.created_at).toLocaleString()}
                        </Typography>
                      </Stack>
                      {a.selected_option && <Typography variant="body2"><strong>{a.selected_option}</strong></Typography>}
                      <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>{a.body}</Typography>
                      <AnswerReplies answer={a} reqId={req.id} />
                    </div>
                  ))}
                </Stack>
              )}
            </Section>
            {(manage || isOwner) && q.status === 'answered' && <FinalAnswer key={`${q.final_draft_at ?? 'none'}|${q.final_draft ?? ''}`} q={q} req={req} isOwner={isOwner} refresh={refresh} />}
            {q.status === 'confirmed' && (
              <Section title="Final answer">
                <Stack direction="row" sx={{ gap: 0.5, mb: 1 }}>
                  <Chip size="small" color="success" label="Confirmed" />
                  {q.final_answer_ai_drafted && <Chip size="small" color="secondary" variant="outlined" label="Drafted by AI, confirmed by a person" />}
                </Stack>
                <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>{q.final_answer ?? '—'}</Typography>
                {isOwner && (
                  <Button size="small" sx={{ mt: 1 }} disabled={action.busy}
                    onClick={() => void action.run(() => endpoints.reopenQuestion(req.id, q.id), refresh)}>
                    Reopen question
                  </Button>
                )}
                <ActionError error={action.error} />
              </Section>
            )}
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
            {canReassign && <Reassign q={q} req={req} onDone={refresh} />}
          </Section>
        </Grid>
      </Grid>
    </Stack>
  );
}
