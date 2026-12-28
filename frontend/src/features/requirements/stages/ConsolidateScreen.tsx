import Alert from '@mui/material/Alert';
import Button from '@mui/material/Button';
import Chip from '@mui/material/Chip';
import CircularProgress from '@mui/material/CircularProgress';
import Grid from '@mui/material/Grid';
import LinearProgress from '@mui/material/LinearProgress';
import List from '@mui/material/List';
import ListItem from '@mui/material/ListItem';
import ListItemText from '@mui/material/ListItemText';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import { useState } from 'react';
import { useNavigate } from 'react-router';

import { endpoints } from '../../../shared/api/endpoints';
import type { AgentRun, Conflict, Decision, Item, Member, Question } from '../../../shared/api/types';
import { useApi } from '../../../shared/api/useApi';
import { ActionError, Empty, Loadable, Section } from '../../../shared/ui/common';
import { humanize } from '../../../shared/ui/format';
import { useAction } from '../../../shared/ui/useAction';
import { unusable } from '../emptyReason';
import { advanceTo, runAgentToEnd, type TabProps } from '../shared';
import { AnswerCheck } from './AnswerCheck';
import { StageFooter } from './parts';

interface Data {
  questions: Question[];
  conflicts: Conflict[];
  decisions: Decision[];
  items: Item[];
  members: Member[];
  runs: AgentRun[];
}

function Consolidated({ data, onAsk }: { data: Data; onAsk: (q: Question) => void }) {
  const confirmed = data.questions.filter((q) => q.status === 'confirmed');
  const open = data.questions.filter((q) => ['open', 'answered'].includes(q.status));
  const assumptions = data.items.filter((i) => i.item_type === 'assumption' && i.confirmation_state !== 'rejected');
  const rows: { key: string; kind: string; color: 'success' | 'info' | 'warning' | 'default'; text: string; source: string; q?: Question }[] = [
    ...confirmed.map((q) => {
      const a = q.answers.find((x) => x.is_accepted) ?? q.answers[0];
      return { key: q.key, kind: 'Confirmed', color: 'success' as const,
        text: `${q.text} → ${q.final_answer ?? `${a?.selected_option ? `${a.selected_option}. ` : ''}${a?.body ?? ''}`}`,
        source: a?.author_name ?? q.owner_name ?? '' };
    }),
    ...data.decisions.map((d) => ({ key: d.key, kind: 'Decision', color: 'info' as const,
      text: `${d.title}: ${d.decision}`, source: d.decided_by_name ?? '' })),
    ...assumptions.map((i) => ({ key: i.key, kind: 'Assumption', color: 'warning' as const,
      text: i.title, source: humanize(i.confirmation_state) })),
    ...open.map((q) => ({ key: q.key, kind: 'Open', color: 'default' as const,
      text: q.text, source: q.owner_name ?? 'Unassigned', q })),
  ];
  return (
    <Section title={`Consolidated requirement · ${rows.length} statements`}>
      {rows.length === 0 ? <Empty>Nothing confirmed yet.</Empty> : (
        <List dense disablePadding>
          {rows.map((r) => (
            <ListItem key={`${r.kind}-${r.key}`} divider
              secondaryAction={r.q && <Button size="small" onClick={() => r.q && onAsk(r.q)}>Open</Button>}>
              <Chip size="small" color={r.color} label={r.kind} sx={{ mr: 1.5, minWidth: 92 }} />
              <ListItemText primary={`${r.key} · ${r.text}`} secondary={r.source} />
            </ListItem>
          ))}
        </List>
      )}
    </Section>
  );
}

function Overdue({ data, req, canManage, onDone }: { data: Data; req: TabProps['req']; canManage: boolean; onDone: () => void }) {
  const action = useAction();
  const navigate = useNavigate();
  const overdue = data.questions.filter((q) => q.is_overdue);
  return (
    <Section title={`Overdue responses · ${overdue.length}`}>
      {overdue.length === 0 ? <Empty>No overdue questions.</Empty> : (
        <Stack spacing={1.5}>
          {overdue.map((q) => (
            <div key={q.id}>
              <Typography variant="body2"><strong>{q.key}</strong> · {q.owner_name ?? 'Unassigned'} · due {q.due_date}</Typography>
              <Typography variant="body2" color="text.secondary" sx={{ mb: 0.5 }}>{q.text}</Typography>
              {canManage && (
                <Stack direction="row" spacing={1}>
                  <Button size="small" variant="outlined" disabled={action.busy}
                    onClick={() => void action.run(() => endpoints.remind(req.id, [q.id]), onDone)}>Send reminder</Button>
                  <Button size="small" disabled={action.busy}
                    onClick={() => void action.run(() => endpoints.remind(req.id, [q.id], true), onDone)}>Escalate to manager</Button>
                  <Button size="small" onClick={() => navigate(`?tab=discovery&q=${q.id}`)}>Reassign</Button>
                </Stack>
              )}
            </div>
          ))}
        </Stack>
      )}
      <ActionError error={action.error} />
    </Section>
  );
}

function Screen({ data, refresh, ...props }: { data: Data; refresh: () => void } & TabProps) {
  const { req, can, onChanged } = props;
  const navigate = useNavigate();
  const action = useAction();
  const open = data.conflicts.filter((c) => c.status === 'open');
  const blocking = open.filter((c) => c.origin !== 'ai').length;
  const unresolved = data.questions.filter((q) => ['open', 'answered'].includes(q.status)).length;
  const weak = unusable(data.questions).map((q) => q.key);
  const editable = can('requirement.edit') && !req.is_locked && !['in_review', 'approved', 'rejected'].includes(req.status);
  const [writing, setWriting] = useState(false);
  // A specification already exists: open it instead of asking the AI again (Regenerate is on Generate).
  const generated = data.items.some((i) => i.confirmation_state !== 'rejected');
  const openSpec = () =>
    void action.run(
      () => advanceTo(req, 'generation', 'Consolidated; opening the specification', endpoints.move),
      () => { onChanged(); navigate('?tab=generate'); },
    );
  // Stay here while the AI writes the specification; open Generate only once it is there.
  const generate = () =>
    void action.run(async () => {
      setWriting(true);
      try {
        await advanceTo(req, 'generation', 'Consolidated; generating the specification', endpoints.move);
        await runAgentToEnd(req.id, 'requirement_engineer', 'Generating the specification failed');
      } finally {
        setWriting(false);
      }
    }, () => { onChanged(); navigate('?tab=generate'); });
  return (
    <Stack spacing={2}>
      <AnswerCheck req={req} warnings={data.conflicts} questions={data.questions} members={data.members} runs={data.runs}
        canRun={editable && can('requirement.analyze')} canAct={editable && can('decision.record')} onDone={refresh} />
      <Grid container spacing={2}>
        <Grid size={{ xs: 12, md: 8 }}>
          <Consolidated data={data} onAsk={(q) => navigate(`?tab=discovery&q=${q.id}`)} />
        </Grid>
        <Grid size={{ xs: 12, md: 4 }}>
          <Stack spacing={2}>
            <Overdue data={data} req={req} canManage={can('stakeholder.manage') && !req.is_locked} onDone={refresh} />
            <Section title="Ready to generate?">
              <Typography variant="body2" color="text.secondary">
                The Requirement Engineer drafts user stories, acceptance criteria, NFRs, rules and edge cases from
                the confirmed answers and decisions. Everything it writes is a suggestion until a person confirms it.
              </Typography>
              {weak.length > 0 && (
                <Alert severity="warning" sx={{ mt: 1 }}>
                  {weak.join(', ')} {weak.length === 1 ? 'looks' : 'look'} like test or random text. You can still generate, but the
                  specification will have gaps.
                </Alert>
              )}
              {unresolved > 0 && (
                <Alert severity="warning" sx={{ mt: 1 }}>
                  {unresolved} question{unresolved === 1 ? ' is' : 's are'} unresolved; they will be marked open in the spec.
                </Alert>
              )}
            </Section>
          </Stack>
        </Grid>
      </Grid>
      {writing && (
        <Alert severity="info" icon={false} role="status">
          <Typography variant="body2" sx={{ mb: 1 }}>
            AI is writing the specification from the confirmed answers: user stories, acceptance criteria, requirements,
            rules and edge cases. This usually takes 10 to 30 seconds; Generate opens when it is done.
          </Typography>
          <LinearProgress aria-label="AI is writing the specification" />
        </Alert>
      )}
      <ActionError error={action.error} />
      <StageFooter summary={
        blocking > 0 ? `${blocking} open conflict(s) block approval until decided.`
          : open.length > 0 ? `${open.length} warning(s) about the answers not reviewed yet.`
            : 'No open conflicts.'}>
        <Button onClick={() => navigate('?tab=discovery')}>Back to questions</Button>
        {editable && can('requirement.analyze') && (
          <Button variant="contained" disabled={action.busy} onClick={generated ? openSpec : generate}
            startIcon={writing ? <CircularProgress size={16} color="inherit" /> : undefined}>
            {writing ? 'Writing…' : generated ? 'Open specification' : action.error ? 'Try again' : 'Generate spec'}
          </Button>
        )}
      </StageFooter>
    </Stack>
  );
}

/** Stage 5 (mocks 12–13): consolidated answers, conflicts and decisions, overdue responses. */
export function ConsolidateScreen(props: TabProps) {
  const [tick, setTick] = useState(0);
  const id = props.req.id;
  const state = useApi(async (): Promise<Data> => {
    const [questions, conflicts, decisions, items, members, runs] = await Promise.all([
      endpoints.questions(id), endpoints.conflicts(id), endpoints.decisions(id), endpoints.items(id),
      endpoints.members(props.req.project_id), endpoints.agentRuns(id),
    ]);
    return { questions, conflicts, decisions, items, members, runs };
  }, `${id}|${tick}`);
  return (
    <Loadable state={state}>
      {(data) => <Screen data={data} refresh={() => setTick((t) => t + 1)} {...props} />}
    </Loadable>
  );
}
