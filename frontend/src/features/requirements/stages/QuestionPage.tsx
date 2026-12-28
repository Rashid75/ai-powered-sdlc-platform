import Alert from '@mui/material/Alert';
import Button from '@mui/material/Button';
import Chip from '@mui/material/Chip';
import Divider from '@mui/material/Divider';
import FormControlLabel from '@mui/material/FormControlLabel';
import CircularProgress from '@mui/material/CircularProgress';
import Grid from '@mui/material/Grid';
import LinearProgress from '@mui/material/LinearProgress';
import MenuItem from '@mui/material/MenuItem';
import Radio from '@mui/material/Radio';
import RadioGroup from '@mui/material/RadioGroup';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import { useState } from 'react';
import { useSearchParams } from 'react-router';

import { endpoints } from '../../../shared/api/endpoints';
import type { Answer, AnswerAssist, Question } from '../../../shared/api/types';
import { useApi } from '../../../shared/api/useApi';
import { ActionError, Empty, Section, StatusChip } from '../../../shared/ui/common';
import { humanize } from '../../../shared/ui/format';
import { useAction } from '../../../shared/ui/useAction';
import { useSession } from '../../session/useSession';
import { looksLikePlaceholder } from '../answerRules';
import { usePlaceholderWarning } from '../PlaceholderWarning';
import type { TabProps } from '../shared';
import { ComingLater, Facts } from './parts';

/** Gaps the AI leaves where only the person knows the fact. */
const GAP = /\[\s*confirm\b[^\]]*\]/gi;

/** With `final`, the requirement owner answers their own question: nobody else would review
 * it, so saving the answer confirms it as the final answer. */
function AnswerForm({ q, reqId, onDone, final = false }: { q: Question; reqId: string; onDone: () => void; final?: boolean }) {
  const [option, setOption] = useState('');
  const [body, setBody] = useState('');
  const [assist, setAssist] = useState<AnswerAssist | null>(null);
  const [helping, setHelping] = useState(false);
  const action = useAction();
  const warning = usePlaceholderWarning(final ? 'Save anyway' : 'Submit anyway');
  const options = q.options ?? [];
  const gaps = body.match(GAP) ?? [];
  // What the person typed so far is their notes; the AI drafts from those and the requirement.
  const help = () => {
    setHelping(true);
    void action.run(async () => {
      try {
        const draft = await endpoints.assistAnswer(reqId, q.id, body.trim());
        setAssist(draft);
        setBody(draft.answer);
      } finally {
        setHelping(false);
      }
    });
  };
  return (
    <Section title="Your answer">
      <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
        Type rough notes, or nothing, and let the AI write a draft. It leaves gaps marked [confirm: …] for facts only you know.
      </Typography>
      {options.length > 0 && (
        <RadioGroup value={option} onChange={(e) => setOption(e.target.value)} aria-label="Answer options">
          {options.map((o) => <FormControlLabel key={o} value={o} control={<Radio />} label={o} />)}
        </RadioGroup>
      )}
      {helping && <LinearProgress aria-label="AI is drafting your answer" sx={{ mt: 1 }} />}
      <TextField fullWidth multiline minRows={3} label={options.length ? 'Details' : 'Answer'} value={body}
        onChange={(e) => setBody(e.target.value)} sx={{ mt: 1 }} disabled={helping}
        helperText={assist ? `Drafted by AI (${assist.model_id}). Check every word: it is submitted as your answer.` : undefined} />
      {gaps.length > 0 && (
        <Alert severity="warning" sx={{ mt: 1 }}>
          <strong>Fill in {gaps.length === 1 ? 'this gap' : `these ${gaps.length} gaps`}</strong> with the real answer before submitting:
          <ul style={{ margin: '4px 0 0', paddingLeft: 20 }}>{gaps.map((g, i) => <li key={`${g}-${i}`}>{g}</li>)}</ul>
        </Alert>
      )}
      <ActionError error={action.error} />
      <Stack direction="row" spacing={1} sx={{ mt: 1.5, alignItems: 'center', flexWrap: 'wrap', rowGap: 1 }}>
        <Button variant="outlined" disabled={action.busy} onClick={help}
          startIcon={helping ? <CircularProgress size={16} color="inherit" /> : undefined}>
          {helping ? 'Writing…' : assist ? 'Rewrite with AI' : 'Help me write with AI'}
        </Button>
        <ComingLater label="Attach evidence" />
        <Button variant="contained" sx={{ ml: 'auto' }} disabled={action.busy || body.trim().length === 0 || gaps.length > 0}
          onClick={() => {
            const submit = () => void action.run(
              () => (final ? endpoints.answerAsFinal : endpoints.answer)(reqId, q.id, body.trim(), option, assist !== null),
              () => { setBody(''); setOption(''); setAssist(null); onDone(); });
            // A chosen option already answers the question, whatever the details say.
            if (option) submit(); else warning.guard(body, submit);
          }}>
          {final ? 'Save as final answer' : 'Submit answer'}
        </Button>
      </Stack>
      {warning.dialog}
      {final && (
        <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1 }}>
          You own this requirement, so no one else reviews your answer: it is confirmed when you save it. You can reopen it later.
        </Typography>
      )}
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

/** Each time the owner sent the question back, and why. The latest reason stands out: it is
 * what the assignee needs to act on. */
function ReopenHistory({ q, isAssignee }: { q: Question; isAssignee: boolean }) {
  const reopens = q.reopens ?? [];
  const [latest, ...older] = reopens;
  if (!latest) return null;
  const when = (at: string) => new Date(at).toLocaleString();
  const from = (s: string | null) => (s === 'confirmed' ? ' after it was confirmed' : s === 'answered' ? ' from review' : '');
  return (
    <Section title={`Reopen history · ${reopens.length}`}>
      <Alert severity="warning" icon={false} variant={q.status === 'open' ? 'standard' : 'outlined'} aria-label="Latest reopen">
        <Typography variant="body2" sx={{ fontWeight: 600 }}>
          {isAssignee && q.status === 'open' ? 'Sent back to you' : 'Reopened'} by {latest.by_name ?? 'the requirement owner'}{from(latest.from_status)}
        </Typography>
        <Typography variant="caption" color="text.secondary">{when(latest.created_at)}</Typography>
        <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap', mt: 0.5 }}>{latest.reason}</Typography>
      </Alert>
      {older.length > 0 && (
        <Stack spacing={1} divider={<Divider flexItem />} sx={{ mt: 1.5 }}>
          {older.map((r) => (
            <div key={r.created_at}>
              <Typography variant="caption" color="text.secondary">
                {r.by_name ?? 'The requirement owner'}{from(r.from_status)} · {when(r.created_at)}
              </Typography>
              <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>{r.reason}</Typography>
            </div>
          ))}
        </Stack>
      )}
    </Section>
  );
}

/** The requirement owner sends a question back to its assignee and says why: the reason is
 * shown to the assignee and kept in the question's discussion. */
function ReopenForm({ q, reqId, refresh, onCancel }: { q: Question; reqId: string; refresh: () => void; onCancel: () => void }) {
  const [reason, setReason] = useState('');
  const action = useAction();
  return (
    <Stack spacing={1} sx={{ width: '100%', mt: 1.5 }}>
      <TextField fullWidth multiline minRows={2} autoFocus label="Why reopen?" value={reason} onChange={(e) => setReason(e.target.value)}
        helperText={`${q.owner_name ?? 'The assignee'} sees this at the top of the question, in its reopen history.`} />
      <ActionError error={action.error} />
      <Stack direction="row" spacing={1}>
        <Button variant="contained" color="warning" disabled={action.busy || reason.trim().length < 3}
          onClick={() => void action.run(() => endpoints.reopenQuestion(reqId, q.id, reason.trim()), refresh)}>
          Reopen
        </Button>
        <Button disabled={action.busy} onClick={onCancel}>Cancel</Button>
      </Stack>
    </Stack>
  );
}

/** A standalone Reopen button that opens the reason form in its place. */
function ReopenButton({ q, reqId, label, refresh }: { q: Question; reqId: string; label: string; refresh: () => void }) {
  const [open, setOpen] = useState(false);
  if (open) return <ReopenForm q={q} reqId={reqId} refresh={refresh} onCancel={() => setOpen(false)} />;
  return <Button size="small" sx={{ mt: 1, alignSelf: 'flex-start' }} onClick={() => setOpen(true)}>{label}</Button>;
}

/** Review: the requirement owner asks the AI to draft the final answer from the answers,
 * replies and discussion; reviewers add their input to the draft; the owner confirms the whole
 * question, or reopens it for the assignee when the draft shows it is not good enough. */
function FinalAnswer({ q, req, isConfirmer, refresh }: { q: Question; req: TabProps['req']; isConfirmer: boolean; refresh: () => void }) {
  const [text, setText] = useState(q.final_draft ?? '');
  const action = useAction();
  const owner = q.confirmer_name ?? req.owner_name ?? 'The requirement owner';
  const assignee = q.owner_name ?? 'the assignee';
  // Track drafting on its own so only the AI step shows the loader.
  const [drafting, setDrafting] = useState(false);
  const draft = () => {
    setDrafting(true);
    void action.run(() => endpoints.draftFinalAnswer(req.id, q.id).finally(() => setDrafting(false)), refresh);
  };
  const spinner = drafting ? <CircularProgress size={16} color="inherit" /> : undefined;
  const draftingNote = drafting && (
    <Stack spacing={0.75} sx={{ mb: 1.5 }} role="status">
      <LinearProgress aria-label="AI is drafting the final answer" />
      <Typography variant="body2" color="text.secondary">
        The AI is combining the answers, replies and discussion. This can take a few seconds.
      </Typography>
    </Stack>
  );
  // While the owner writes the reason, the form takes the place of the action buttons.
  const [reopening, setReopening] = useState(false);
  const warning = usePlaceholderWarning('Confirm anyway');
  const reopen = <Button disabled={action.busy} onClick={() => setReopening(true)}>Reopen for {assignee}</Button>;
  const reopenForm = <ReopenForm q={q} reqId={req.id} refresh={refresh} onCancel={() => setReopening(false)} />;
  if (q.final_draft == null) {
    return (
      <Section title="Final answer">
        {isConfirmer ? (
          <>
            {draftingNote}
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
              {assignee} sent this for review. The AI combines the answers, replies and discussion into one final answer for you to check.
            </Typography>
            {reopening ? reopenForm : (
              <Stack direction="row" spacing={1}>
                <Button variant="contained" disabled={action.busy} onClick={draft} startIcon={spinner}>
                  {drafting ? 'Drafting…' : 'Draft final answer with AI'}
                </Button>
                {reopen}
              </Stack>
            )}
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
      {draftingNote}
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
        helperText={`Drafted by AI (${q.final_draft_model ?? 'model'}). Add your input by editing it; ${isConfirmer ? 'you confirm it' : `${owner} confirms it`}, not the AI.`} />
      <ActionError error={action.error} />
      {reopening ? reopenForm : (
      <Stack direction="row" spacing={1} sx={{ mt: 1.5, alignItems: 'center' }}>
        {!isConfirmer && (
          <Button variant="outlined" disabled={action.busy || !changed || !text.trim()}
            onClick={() => void action.run(() => endpoints.editFinalDraft(req.id, q.id, text.trim()), refresh)}>
            Save my input
          </Button>
        )}
        {isConfirmer && (
          <Button variant="outlined" disabled={action.busy} onClick={draft} startIcon={spinner}>
            {drafting ? 'Drafting…' : 'Draft again with AI'}
          </Button>
        )}
        {isConfirmer && reopen}
        {isConfirmer && (
          <Button variant="contained" sx={{ ml: 'auto' }} disabled={action.busy || !text.trim()}
            onClick={() => warning.guard(text, () => void action.run(() => endpoints.confirmQuestion(req.id, q.id, text.trim()), refresh))}>
            Confirm question
          </Button>
        )}
      </Stack>
      )}
      {warning.dialog}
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

/** The due date is the requirement owner's call (they started the flow); the assignee is told. */
function DueDate({ q, req, onDone }: { q: Question; req: TabProps['req']; onDone: () => void }) {
  const [due, setDue] = useState(q.due_date ?? '');
  const action = useAction();
  const today = new Date().toISOString().slice(0, 10);
  const save = (value: string | null) => action.run(() => endpoints.updateQuestion(req.id, q.id, { due_date: value }), onDone);
  return (
    <Stack spacing={1} sx={{ mt: 2 }}>
      <TextField type="date" size="small" label="Due date" value={due} onChange={(e) => setDue(e.target.value)}
        slotProps={{ inputLabel: { shrink: true }, htmlInput: { min: today, 'aria-label': 'Due date' } }}
        helperText="Only you, as the requirement owner, can change this. The assignee is notified." />
      <Stack direction="row" spacing={1}>
        <Button size="small" variant="outlined" disabled={action.busy || !due || due === (q.due_date ?? '') || due < today}
          onClick={() => void save(due)}>
          Set due date
        </Button>
        {q.due_date && (
          <Button size="small" color="inherit" disabled={action.busy} onClick={() => { setDue(''); void save(null); }}>
            Clear
          </Button>
        )}
      </Stack>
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
  // Who reviews and confirms the final answer: the requirement owner, or the reviewer who
  // raised the question (never the person who answered it).
  const confirmerId = q.confirmer_id ?? req.owner_id;
  const confirmerName = q.confirmer_name ?? req.owner_name ?? 'the requirement owner';
  const isConfirmer = confirmerId === me?.user.id && !req.is_locked;
  const isOwner = req.owner_id === me?.user.id && !req.is_locked;
  // Only the person the question is assigned to answers; everyone else comments below. The
  // question stays with them until they send it for review.
  const answerable = q.status === 'open';
  const isAssignee = q.owner_id === me?.user.id;
  const canAnswer = answerable && isAssignee;
  // The requirement owner answering their own question: there is no one else to review it.
  const selfConfirm = canAnswer && confirmerId === me?.user.id;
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
                {q.raised_in_review && <Chip size="small" color="warning" variant="outlined" label="Raised in review" />}
                {q.is_overdue && <Chip size="small" color="error" label="Overdue" />}
              </Stack>
              <Typography variant="body2" color="text.secondary"><strong>Why we ask:</strong> {q.rationale ?? 'Needed to complete the requirement.'}</Typography>
            </Section>
            {canAnswer && <AnswerForm q={q} reqId={req.id} onDone={refresh} final={selfConfirm} />}
            {isAssignee && q.status === 'answered' && (
              <Alert severity="success">Sent for review. {confirmerName} confirms the final answer, or reopens it for you.</Alert>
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
                        {a.ai_assisted && <Chip size="small" color="secondary" variant="outlined" label="AI-assisted" />}
                      </Stack>
                      {a.selected_option && <Typography variant="body2"><strong>{a.selected_option}</strong></Typography>}
                      <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>{a.body}</Typography>
                      <AnswerReplies answer={a} reqId={req.id} />
                    </div>
                  ))}
                </Stack>
              )}
            </Section>
            {(manage || isOwner || isConfirmer) && q.status === 'answered' && <FinalAnswer key={`${q.final_draft_at ?? 'none'}|${q.final_draft ?? ''}`} q={q} req={req} isConfirmer={isConfirmer} refresh={refresh} />}
            {q.status === 'confirmed' && (
              <Section title="Final answer">
                <Stack direction="row" sx={{ gap: 0.5, mb: 1 }}>
                  <Chip size="small" color="success" label="Confirmed" />
                  {q.final_answer_ai_drafted && <Chip size="small" color="secondary" variant="outlined" label="Drafted by AI, confirmed by a person" />}
                </Stack>
                <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>{q.final_answer ?? '—'}</Typography>
                {looksLikePlaceholder(q.final_answer ?? '') && (
                  <Alert severity="warning" sx={{ mt: 1.5 }}>
                    This looks like test or random text, so the specification will have gaps.
                    {isConfirmer ? ' Reopen the question to get a real answer.' : ` ${confirmerName} can reopen the question.`}
                  </Alert>
                )}
                {isConfirmer && <ReopenButton q={q} reqId={req.id} label="Reopen question" refresh={refresh} />}
                <ActionError error={action.error} />
              </Section>
            )}
            <Discussion q={q} reqId={req.id} />
          </Stack>
        </Grid>
        <Grid size={{ xs: 12, md: 4 }}>
          <Stack spacing={2}>
          <Section title="Details">
            <Facts rows={[
              ['Assigned to', q.owner_name ?? 'Unassigned'],
              ['Confirmed by', q.raised_in_review ? `${confirmerName} (raised it in review)` : confirmerName],
              ['Suggested role', q.suggested_role ? humanize(q.suggested_role) : '—'],
              ['Due', q.due_date ?? '—'],
              ['Requirement', `${req.key} · ${req.title}`],
              ['Reminders', String(q.reminder_count ?? 0)],
            ]} />
            {canReassign && <Reassign q={q} req={req} onDone={refresh} />}
            {manage && isOwner && !['confirmed', 'closed'].includes(q.status) && <DueDate q={q} req={req} onDone={refresh} />}
          </Section>
          <ReopenHistory q={q} isAssignee={isAssignee} />
          {canAnswer && !selfConfirm && (
            <Section title="Review">
              <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                {q.answers.length === 0
                  ? `Submit your answer first, then send it for review to ${confirmerName}.`
                  : `Done answering? ${confirmerName} then confirms the final answer, or sends it back to you.`}
              </Typography>
              <Button fullWidth variant="contained" color="success" disabled={action.busy || q.answers.length === 0}
                onClick={() => void action.run(() => endpoints.sendQuestionForReview(req.id, q.id), refresh)}>
                Send for review
              </Button>
              <ActionError error={action.error} />
            </Section>
          )}
          </Stack>
        </Grid>
      </Grid>
    </Stack>
  );
}
