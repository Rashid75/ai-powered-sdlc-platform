import SearchOutlined from '@mui/icons-material/SearchOutlined';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Card from '@mui/material/Card';
import CardActionArea from '@mui/material/CardActionArea';
import CardContent from '@mui/material/CardContent';
import Chip from '@mui/material/Chip';
import FormControlLabel from '@mui/material/FormControlLabel';
import Grid from '@mui/material/Grid';
import InputAdornment from '@mui/material/InputAdornment';
import MenuItem from '@mui/material/MenuItem';
import Paper from '@mui/material/Paper';
import Stack from '@mui/material/Stack';
import Switch from '@mui/material/Switch';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import { useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router';

import { endpoints } from '../../../shared/api/endpoints';
import type { Question } from '../../../shared/api/types';
import { useApi } from '../../../shared/api/useApi';
import { ActionError, Empty, Loadable } from '../../../shared/ui/common';
import { humanize } from '../../../shared/ui/format';
import { useAction } from '../../../shared/ui/useAction';
import { useSession } from '../../session/useSession';
import { advanceTo, unconfirmedCount, type TabProps } from '../shared';
import { AddQuestion } from './AddQuestion';
import { ComingLater, StageFooter } from './parts';
import { QuestionPage } from './QuestionPage';
import { ReviewDrafts } from './ReviewDrafts';

const COLUMNS: [string, string, (q: Question) => boolean][] = [
  ['open', 'Open', (q) => q.status === 'open'],
  ['answered', 'In review · owner confirms', (q) => q.status === 'answered'],
  ['confirmed', 'Confirmed', (q) => q.status === 'confirmed' || q.status === 'closed'],
];

function QuestionCard({ q, onOpen }: { q: Question; onOpen: () => void }) {
  return (
    <Card variant="outlined">
      <CardActionArea onClick={onOpen} aria-label={`Open ${q.key}`}>
        <CardContent sx={{ py: 1.25 }}>
          <Stack direction="row" sx={{ gap: 0.5, flexWrap: 'wrap', mb: 0.5, alignItems: 'center' }}>
            <Typography variant="caption" sx={{ fontWeight: 700 }}>{q.key}</Typography>
            {q.section && <Chip size="small" variant="outlined" label={humanize(q.section)} />}
            {q.is_overdue && <Chip size="small" color="error" label="Overdue" />}
            {!q.is_overdue && q.status === 'open' && q.due_date && <Chip size="small" variant="outlined" label={`Due ${q.due_date}`} />}
            {q.escalated_at && <Chip size="small" color="warning" label="Escalated" />}
          </Stack>
          <Typography variant="body2" sx={{ mb: 0.5 }}>{q.text}</Typography>
          <Typography variant="caption" color="text.secondary">
            {q.owner_name ?? 'Unassigned'} · {q.is_mandatory ? 'Mandatory' : 'Optional'}
          </Typography>
        </CardContent>
      </CardActionArea>
    </Card>
  );
}

interface Filters { text: string; owner: string; section: string; need: string; due: string; mine: boolean }
const NO_FILTERS: Filters = { text: '', owner: '', section: '', need: '', due: '', mine: false };

function inDays(date: string, days: number) {
  const limit = new Date();
  limit.setDate(limit.getDate() + days);
  return date <= limit.toISOString().slice(0, 10);
}

function matches(q: Question, f: Filters, meId: string | undefined) {
  const text = f.text.trim().toLowerCase();
  if (text && !`${q.key} ${q.text}`.toLowerCase().includes(text)) return false;
  if (f.mine && q.owner_id !== meId) return false;
  if (f.owner === '__none' ? q.owner_id : f.owner && q.owner_id !== f.owner) return false;
  if (f.section && q.section !== f.section) return false;
  if (f.need === 'mandatory' && !q.is_mandatory) return false;
  if (f.need === 'optional' && q.is_mandatory) return false;
  if (f.due === 'overdue' && !q.is_overdue) return false;
  if (f.due === 'week' && !(q.due_date && q.status === 'open' && inDays(q.due_date, 7))) return false;
  if (f.due === 'none' && q.due_date) return false;
  return true;
}

/** Filters above the board; they narrow the columns, not the progress counts. */
function FilterBar({ questions, value, onChange, shown }: {
  questions: Question[]; value: Filters; onChange: (f: Filters) => void; shown: number;
}) {
  const owners = [...new Map(questions.filter((q) => q.owner_id).map((q) => [q.owner_id as string, q.owner_name ?? 'Unknown'])).entries()]
    .sort((a, b) => a[1].localeCompare(b[1]));
  const sections = [...new Set(questions.map((q) => q.section).filter((x): x is string => Boolean(x)))].sort();
  const set = (k: keyof Filters) => (e: { target: { value: string } }) => onChange({ ...value, [k]: e.target.value });
  const active = JSON.stringify(value) !== JSON.stringify(NO_FILTERS);
  const select = { minWidth: 150 } as const;
  return (
    <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 3 }} role="search" aria-label="Filter questions">
      <Stack direction={{ xs: 'column', md: 'row' }} spacing={1.25} sx={{ alignItems: { md: 'center' }, flexWrap: 'wrap', rowGap: 1.25 }}>
        <TextField size="small" placeholder="Search key or text" value={value.text} onChange={set('text')} sx={{ minWidth: 220, flexGrow: 1 }}
          slotProps={{ htmlInput: { 'aria-label': 'Search questions' }, input: { startAdornment: <InputAdornment position="start"><SearchOutlined fontSize="small" /></InputAdornment> } }} />
        <TextField select size="small" label="Assigned to" value={value.owner} onChange={set('owner')} sx={select}>
          <MenuItem value="">Anyone</MenuItem>
          <MenuItem value="__none">Unassigned</MenuItem>
          {owners.map(([id, name]) => <MenuItem key={id} value={id}>{name}</MenuItem>)}
        </TextField>
        <TextField select size="small" label="Section" value={value.section} onChange={set('section')} sx={select}>
          <MenuItem value="">All sections</MenuItem>
          {sections.map((x) => <MenuItem key={x} value={x}>{humanize(x)}</MenuItem>)}
        </TextField>
        <TextField select size="small" label="Need" value={value.need} onChange={set('need')} sx={select}>
          <MenuItem value="">All</MenuItem>
          <MenuItem value="mandatory">Mandatory</MenuItem>
          <MenuItem value="optional">Optional</MenuItem>
        </TextField>
        <TextField select size="small" label="Due" value={value.due} onChange={set('due')} sx={select}>
          <MenuItem value="">Any time</MenuItem>
          <MenuItem value="overdue">Overdue</MenuItem>
          <MenuItem value="week">Due in 7 days</MenuItem>
          <MenuItem value="none">No due date</MenuItem>
        </TextField>
        <FormControlLabel sx={{ mr: 0 }} label="Assigned to me"
          control={<Switch size="small" checked={value.mine} onChange={(e) => onChange({ ...value, mine: e.target.checked })} />} />
        {active && (
          <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
            <Typography variant="body2" color="text.secondary" sx={{ whiteSpace: 'nowrap' }}>Showing {shown} of {questions.length}</Typography>
            <Button size="small" onClick={() => onChange(NO_FILTERS)}>Clear</Button>
          </Stack>
        )}
      </Stack>
    </Paper>
  );
}

function Board({ questions, refresh, ...props }: { questions: Question[]; refresh: () => void } & TabProps) {
  const { req, can, onChanged } = props;
  const [, setParams] = useSearchParams();
  const navigate = useNavigate();
  const action = useAction();
  const [notice, setNotice] = useState<string>();
  const [reviewing, setReviewing] = useState(false);
  const { me } = useSession();
  const [filters, setFilters] = useState<Filters>(NO_FILTERS);
  const sent = questions.filter((q) => q.status !== 'draft');
  const visible = sent.filter((q) => matches(q, filters, me?.user.id));
  const answered = sent.filter((q) => ['answered', 'confirmed', 'closed'].includes(q.status)).length;
  const mandatoryOpen = sent.filter((q) => q.is_mandatory && ['open', 'answered'].includes(q.status)).length;
  const overdue = sent.filter((q) => q.is_overdue).length;
  const open = sent.filter((q) => q.status === 'open');
  const manage = can('stakeholder.manage') && !req.is_locked;
  const drafts = questions.length - sent.length;
  const unconfirmed = unconfirmedCount(questions);
  // Send the drafts from here: everyone already on the stakeholder list is kept, and a draft
  // without a person goes to the stakeholder in its suggested role (else the analyst).
  const sendDrafts = () =>
    void action.run(async () => {
      const view = await endpoints.stakeholders(req.id);
      const kept = view.assignments.filter((a) => a.status !== 'removed').map((a) => a.id);
      const r = await endpoints.sendPlan(req.id, kept);
      setNotice(`Sent ${r.sent} question${r.sent === 1 ? '' : 's'} to ${r.recipients} ${r.recipients === 1 ? 'person' : 'people'}.`
        + (r.unassigned.length ? ` Not sent (no one to ask): ${r.unassigned.join(', ')}.` : ''));
    }, refresh);
  return (
    <Stack spacing={2}>
      <Stack direction={{ xs: 'column', md: 'row' }} sx={{ gap: 1, alignItems: { md: 'center' } }}>
        <Typography sx={{ flexGrow: 1 }}>
          <strong>{answered} of {sent.length} answered</strong> · {mandatoryOpen} mandatory open · {overdue} overdue
        </Typography>
        {manage && (
          <Button variant="outlined" disabled={action.busy || open.length === 0}
            onClick={() => void action.run(
              () => endpoints.remind(req.id, open.map((q) => q.id)).then((r) => setNotice(`Reminded ${r.notified} open question owner(s) in the app.`)),
              refresh,
            )}>
            Send reminders
          </Button>
        )}
        {manage && <AddQuestion req={req} live onAdded={(n) => { if (n) setNotice(n); refresh(); }} />}
        <ComingLater label="Schedule workshop" variant="outlined" />
      </Stack>
      {notice && <Alert severity="success" onClose={() => setNotice(undefined)}>{notice}</Alert>}
      {drafts > 0 && (
        <Alert severity="info" action={manage && (
          <Stack direction="row" spacing={1}>
            <Button color="inherit" size="small" sx={{ whiteSpace: 'nowrap' }} onClick={() => setReviewing(true)}>Review first</Button>
            <Button variant="contained" size="small" sx={{ whiteSpace: 'nowrap' }} disabled={action.busy} onClick={sendDrafts}>Send now</Button>
          </Stack>
        )}>
          {drafts} draft question{drafts === 1 ? ' has' : 's have'} not been sent yet.
          {' '}Send now gives each one to the person picked for it, or to the stakeholder in its role.
        </Alert>
      )}
      {reviewing && (
        <ReviewDrafts req={req} drafts={questions.filter((q) => q.status === 'draft')}
          onClose={() => setReviewing(false)} onSent={(n) => { setNotice(n); refresh(); }} />
      )}
      <ActionError error={action.error} />
      {sent.length > 0 && <FilterBar questions={sent} value={filters} onChange={setFilters} shown={visible.length} />}
      <Grid container spacing={2}>
        {COLUMNS.map(([key, title, match]) => {
          const items = visible.filter(match);
          return (
            <Grid key={key} size={{ xs: 12, md: 4 }}>
              <Paper variant="outlined" sx={{ p: 1.5, bgcolor: '#F8FAFC', height: '100%' }}
                component="section" aria-label={title}>
                <Typography variant="h3" component="h2" sx={{ mb: 1 }}>{title} · {items.length}</Typography>
                <Stack spacing={1}>
                  {items.length === 0 ? <Empty>{visible.length < sent.length ? 'No questions match the filters.' : 'Nothing here.'}</Empty> : items.map((q) => (
                    <QuestionCard key={q.id} q={q} onOpen={() => setParams({ tab: 'discovery', q: q.id })} />
                  ))}
                </Stack>
              </Paper>
            </Grid>
          );
        })}
      </Grid>
      <StageFooter summary={unconfirmed > 0
        ? `${unconfirmed} question${unconfirmed === 1 ? ' is' : 's are'} not confirmed yet. Consolidate opens once every answer is confirmed.`
        : 'All questions are confirmed.'}>
        <Button onClick={() => setParams({ tab: 'stakeholders' })}>Back</Button>
        {can('requirement.edit') && !req.is_locked && (
          <Button variant="contained" disabled={action.busy || unconfirmed > 0}
            onClick={() => void action.run(
              () => advanceTo(req, 'consolidation', `Consolidating answers (${answered} of ${sent.length} answered)`, endpoints.move),
              () => { onChanged(); navigate('?tab=consolidate'); },
            )}>
            Consolidate answers
          </Button>
        )}
      </StageFooter>
      <Box />
    </Stack>
  );
}

/** Stage 4 (mocks 08, 10): the clarification board, and one question's page. */
export function DiscoveryScreen(props: TabProps) {
  const [params] = useSearchParams();
  const qid = params.get('q');
  const [tick, setTick] = useState(0);
  const state = useApi(() => endpoints.questions(props.req.id), `${props.req.id}|${tick}`);
  const refresh = () => { setTick((t) => t + 1); props.onQuestionsChanged?.(); };
  return (
    <Loadable state={state}>
      {(questions) => {
        const q = qid ? questions.find((x) => x.id === qid) : undefined;
        if (qid && q) return <QuestionPage question={q} refresh={refresh} {...props} />;
        return <Board questions={questions} refresh={refresh} {...props} />;
      }}
    </Loadable>
  );
}
