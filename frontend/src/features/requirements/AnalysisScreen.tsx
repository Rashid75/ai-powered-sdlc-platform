import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Card from '@mui/material/Card';
import CardContent from '@mui/material/CardContent';
import Chip from '@mui/material/Chip';
import Divider from '@mui/material/Divider';
import Grid from '@mui/material/Grid';
import LinearProgress from '@mui/material/LinearProgress';
import Stack from '@mui/material/Stack';
import Tab from '@mui/material/Tab';
import Tabs from '@mui/material/Tabs';
import Typography from '@mui/material/Typography';
import { useEffect, useRef, useState } from 'react';
import { Link as RouterLink, useNavigate } from 'react-router';

import { endpoints } from '../../shared/api/endpoints';
import type { AnalysisView, Citation } from '../../shared/api/types';
import { useApi } from '../../shared/api/useApi';
import { ActionError, Empty, Loadable } from '../../shared/ui/common';
import { useAction } from '../../shared/ui/useAction';
import { advanceTo, type TabProps } from './shared';
import { AddQuestion } from './stages/AddQuestion';

type Finding = AnalysisView['findings'][number];

/** The groups on the screen. Risks sit with gaps: both need an answer before approval. The
 * existing-system group holds what the requirement does to the rest of the project. */
const GROUPS = [
  ['gaps', 'Gaps', ['gap', 'risk']],
  ['existing', 'Existing system', ['conflict', 'duplicate', 'impact', 'reuse', 'dependency']],
  ['decisions', 'Decisions', ['decision']],
  ['ambiguities', 'Ambiguities', ['ambiguity']],
  ['assumptions', 'Assumptions', ['assumption']],
  ['scope', 'Scope questions', ['scope_question']],
] as const;

const SEVERITY_COLOR = { high: 'error', medium: 'warning', low: 'default' } as const;
const KIND_LABEL: Record<string, string> = {
  risk: 'Risk', conflict: 'Conflict', duplicate: 'Duplicate', impact: 'Impact', reuse: 'Reuse',
  dependency: 'Dependency', decision: 'Decision',
};

/** Where an existing-system finding comes from; each chip opens the requirement it cites, or the
 * project's current-system tab for documentation and code. */
const CITED_AS: Record<string, string> = { approved: 'approved', documentation: 'current system', code: 'code' };

function Sources({ citations, projectId }: { citations: Citation[]; projectId: string }) {
  return (
    <Stack direction="row" sx={{ gap: 0.75, flexWrap: 'wrap', mt: 1 }} aria-label="Sources">
      {citations.map((c) => (
        <Chip key={c.ref} size="small" variant="outlined" clickable component={RouterLink}
          // Project documentation lives on the project page; everything else on its requirement.
          to={c.requirement_id ? `/requirements/${c.requirement_id}` : `/projects/${projectId}?tab=current-system`}
          label={c.status === 'code'
            ? `${c.path ?? c.ref}:${c.line ?? ''} · ${c.title} · code`
            : `${c.ref} · ${c.title} · ${CITED_AS[c.status] ?? 'in progress'}`}
          // Long file paths wrap inside the chip, so the line number and commit stay readable.
          sx={{ maxWidth: '100%', height: 'auto', '& .MuiChip-label': { whiteSpace: 'normal', overflowWrap: 'anywhere', py: 0.25 } }} />
      ))}
    </Stack>
  );
}

/** What the run checked against, and a prompt to re-run when answers were confirmed since. */
function Grounding({ view, canRun, busy, onRerun }: { view: AnalysisView; canRun: boolean; busy: boolean; onRerun: () => void }) {
  const g = view.grounding;
  if (!g) return null;
  const docs = g.documents_checked ? ` and ${g.documents_checked} document${g.documents_checked === 1 ? '' : 's'}` : '';
  const code = g.code_repositories
    ? ` Also checked the code index of ${g.code_repositories} repositor${g.code_repositories === 1 ? 'y' : 'ies'} (${g.code_passages ?? 0} relevant entr${g.code_passages === 1 ? 'y' : 'ies'}).`
    : '';
  return (
    <Stack spacing={1} sx={{ mt: 1.5 }}>
      <Typography variant="body2" color="text.secondary">
        {g.requirements_checked === 0
          ? 'No other requirements in this project yet, so there was nothing existing to check against.'
          : `Checked against ${g.requirements_checked} other requirement${g.requirements_checked === 1 ? '' : 's'}${docs} in this project (${g.passages} relevant passage${g.passages === 1 ? '' : 's'}).`}
        {code}
      </Typography>
      {g.new_answers > 0 && (
        <Alert severity="info" action={canRun ? (
          <Button color="inherit" size="small" disabled={busy} onClick={onRerun}>Re-run analysis</Button>
        ) : undefined}>
          {g.new_answers} answer{g.new_answers === 1 ? ' was' : 's were'} confirmed since this analysis. Re-run it to check them for conflicts and open decisions.
        </Alert>
      )}
    </Stack>
  );
}

function ranAgo(iso: string, now = Date.now()): string {
  const minutes = Math.max(0, Math.round((now - new Date(iso).getTime()) / 60000));
  if (minutes < 1) return 'just now';
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  return new Date(iso).toLocaleDateString();
}

function FindingRow({ finding, req, can, onChanged }: { finding: Finding } & TabProps) {
  const action = useAction();
  const open = !req.is_locked;
  return (
    <Box sx={{ py: 2, px: 2.5 }}>
      <Stack direction={{ xs: 'column', md: 'row' }} sx={{ gap: 2, alignItems: 'flex-start', flexWrap: { md: 'wrap' } }}>
        <Chip
          size="small"
          label={KIND_LABEL[finding.kind] ? `${KIND_LABEL[finding.kind]} · ${finding.severity}` : finding.severity}
          color={SEVERITY_COLOR[finding.severity as keyof typeof SEVERITY_COLOR] ?? 'default'}
          variant="outlined"
          sx={{ textTransform: 'capitalize', minWidth: { xs: 72, md: 128 }, flexShrink: 0 }}
        />
        {/* Shrinks to make room for the buttons; when too narrow for both, the buttons go below. */}
        <Box sx={{ minWidth: 0, maxWidth: '100%', flex: { md: '1 1 300px' } }}>
          <Typography sx={{ fontWeight: 600 }}>{finding.title ?? finding.text}</Typography>
          {finding.title && <Typography variant="body2" color="text.secondary">{finding.text}</Typography>}
          {finding.citations && finding.citations.length > 0 && <Sources citations={finding.citations} projectId={req.project_id} />}
          {finding.question_key && (
            <Typography variant="caption" color="text.secondary">
              Question {finding.question_key} drafted
            </Typography>
          )}
        </Box>
        {open && (
          <Stack direction="row" spacing={1} sx={{ flexShrink: 0, ml: { md: 'auto' } }}>
            {can('requirement.edit') && (
              <Button variant="outlined" color="inherit" size="small" disabled={action.busy}
                onClick={() => void action.run(
                  () => endpoints.updateFinding(req.id, finding.id, { status: 'dismissed', resolution_note: 'Dismissed on the AI analysis screen' }),
                  onChanged,
                )}>
                Dismiss
              </Button>
            )}
            {can('stakeholder.manage') && !finding.question_key && (
              <Button variant="outlined" color="inherit" size="small" disabled={action.busy}
                onClick={() => void action.run(() => endpoints.askAboutFinding(req.id, finding.id), onChanged)}>
                Ask stakeholder
              </Button>
            )}
          </Stack>
        )}
      </Stack>
      <ActionError error={action.error} />
    </Box>
  );
}

function Findings({ view, ...props }: { view: AnalysisView } & TabProps) {
  const [group, setGroup] = useState<string>('gaps');
  const counts = Object.fromEntries(
    GROUPS.map(([key, , kinds]) => [key, view.findings.filter((f) => (kinds as readonly string[]).includes(f.kind))]),
  );
  const shown = counts[group] ?? [];
  return (
    <Card>
      <Tabs value={group} onChange={(_, v: string) => setGroup(v)} variant="scrollable" sx={{ px: 1.5, pt: 1 }}
        aria-label="Analysis findings">
        {GROUPS.map(([key, label]) => (
          <Tab key={key} value={key} label={`${label} · ${counts[key]?.length ?? 0}`} sx={{ textTransform: 'none' }} />
        ))}
      </Tabs>
      <Divider />
      {shown.length === 0
        ? <Box sx={{ p: 2.5 }}><Empty>Nothing open in this group.</Empty></Box>
        : shown.map((f, i) => (
          <Box key={f.id}>
            {i > 0 && <Divider />}
            <FindingRow finding={f} {...props} />
          </Box>
        ))}
    </Card>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <Stack direction="row" sx={{ justifyContent: 'space-between', gap: 2, py: 0.75, alignItems: 'center' }}>
      <Typography color="text.secondary" sx={{ flexShrink: 0 }}>{label}</Typography>
      <Box sx={{ textAlign: 'right', fontWeight: 600, minWidth: 0 }}>{children}</Box>
    </Stack>
  );
}

function Profile({ view }: { view: AnalysisView }) {
  const p = view.profile;
  return (
    <Card>
      <CardContent>
        <Typography variant="h3" component="h2" gutterBottom>Detected profile</Typography>
        <Row label="Type">{p.type}</Row>
        <Row label="Impact">
          {p.impact
            ? <Chip size="small" color={p.impact === 'high' ? 'error' : p.impact === 'medium' ? 'warning' : 'default'}
                variant="outlined" sx={{ height: 'auto', maxWidth: '100%', '& .MuiChip-label': { whiteSpace: 'normal', py: 0.5 } }}
                label={`${p.impact[0]?.toUpperCase()}${p.impact.slice(1)}${p.impact_reason ? ` · ${p.impact_reason}` : ''}`} />
            : '—'}
        </Row>
        <Row label="Systems">{p.systems.length ? p.systems.join(', ') : 'None detected'}</Row>
        <Row label="Similar past">
          {p.similar[0]
            ? <RouterLink to={`/requirements/${p.similar[0].id}`}>{p.similar[0].key} {p.similar[0].title}</RouterLink>
            : 'None found'}
        </Row>
      </CardContent>
    </Card>
  );
}

function DraftQuestions({ view, req, can, onChanged, onAdded }: { view: AnalysisView; onAdded: () => void } & TabProps) {
  const q = view.questions;
  const navigate = useNavigate();
  const action = useAction();
  // Moving on records the stage transition (audited) when the requirement is still behind it.
  // The workspace must then reload the requirement: with its old stage it still treats
  // Stakeholders as locked and stays on this screen.
  const next = () =>
    void action.run(
      () => (can('requirement.edit') && !req.is_locked
        ? advanceTo(req, 'stakeholders', 'AI analysis reviewed', endpoints.move)
        : Promise.resolve()),
      () => { onChanged(); void navigate('?tab=stakeholders'); },
    );
  return (
    <Card>
      <CardContent>
        <Typography variant="h3" component="h2">Draft questions ready</Typography>
        <Typography sx={{ fontSize: 40, fontWeight: 700, lineHeight: 1.3, my: 1 }}>{q.drafts}</Typography>
        <Typography color="text.secondary" sx={{ mb: 2 }}>
          {q.mandatory} mandatory, {q.optional} optional
          {q.sections.length > 0 && <>, grouped into {q.sections.map((s) => s.toLowerCase()).join(', ')}</>}.
          {' '}They stay drafts until someone assigns owners and sends them.
        </Typography>
        <Button fullWidth variant="contained" size="large" disabled={action.busy} onClick={next}>
          Next: assign stakeholders
        </Button>
        {can('stakeholder.manage') && !req.is_locked && (
          <Stack sx={{ mt: 1 }}><AddQuestion req={req} onAdded={onAdded} fullWidth /></Stack>
        )}
        <ActionError error={action.error} />
      </CardContent>
    </Card>
  );
}

/** Before the first run: document statements nobody has accepted would be left out silently. */
function PendingStatements({ reqId }: { reqId: string }) {
  const docs = useApi(() => endpoints.documents(reqId), reqId);
  const pending = (docs.data ?? []).reduce((n, d) => n + d.pending, 0);
  if (pending === 0) return null;
  return (
    <Alert severity="info" action={<Button color="inherit" size="small" component={RouterLink} to="?tab=review">Review them</Button>}>
      {pending} document {pending === 1 ? 'statement is' : 'statements are'} not accepted yet, so the analysis will not use {pending === 1 ? 'it' : 'them'}.
    </Alert>
  );
}

/** Stage 2 screen: the latest Requirement Analyst result, its findings in four groups and what to
 * do next. It polls while a run is queued or running so the user lands here and sees it finish. */
export function AnalysisScreen(props: TabProps) {
  const { req, can, onChanged } = props;
  const [tick, setTick] = useState(0);
  const state = useApi(() => endpoints.analysis(req.id), `${req.id}|${tick}`);
  const running = ['queued', 'running'].includes(state.data?.run?.status ?? '');
  useEffect(() => {
    if (!running) return;
    const t = window.setTimeout(() => setTick((n) => n + 1), 1500);
    return () => window.clearTimeout(t);
  }, [running, tick]);
  // When a run finishes, refresh the requirement too: the workflow moves it to AI analysis.
  const wasRunning = useRef(false);
  useEffect(() => {
    if (wasRunning.current && !running) onChanged();
    wasRunning.current = running;
  }, [running, onChanged]);
  const action = useAction();
  const refresh = () => setTick((n) => n + 1);

  return (
    <Loadable state={state}>
      {(view) => {
        const run = view.run;
        if (!run) {
          return (
            <Card><CardContent>
              <Stack spacing={1.5} sx={{ alignItems: 'flex-start' }}>
                <Typography>The Requirement Analyst has not run on this requirement yet.</Typography>
                {!req.is_locked && <PendingStatements reqId={req.id} />}
                {can('requirement.analyze') && !req.is_locked && (
                  <Button variant="contained" disabled={action.busy}
                    onClick={() => void action.run(() => endpoints.runAgent(req.id, 'requirement_analyst'), refresh)}>
                    Run AI analysis
                  </Button>
                )}
                <ActionError error={action.error} />
              </Stack>
            </CardContent></Card>
          );
        }
        return (
          <Grid container spacing={3}>
            <Grid size={{ xs: 12, lg: 8 }}>
              <Stack spacing={3}>
                <Card variant="outlined" sx={{ bgcolor: '#F8FAFC' }}>
                  <CardContent>
                    <Stack direction="row" sx={{ justifyContent: 'space-between', alignItems: 'center', mb: 1.5, gap: 1, flexWrap: 'wrap' }}>
                      <Chip size="small" color="secondary" variant="outlined"
                        label="Requirement Analyst · AI" />
                      <Typography variant="body2" color="text.secondary">
                        {running ? 'Running…' : `Ran ${ranAgo(run.finished_at ?? run.created_at)} on ${run.sources} source${run.sources === 1 ? '' : 's'}`}
                      </Typography>
                    </Stack>
                    {running && <LinearProgress aria-label="AI analysis running" sx={{ mb: 1.5 }} />}
                    {run.status === 'failed' && (
                      <Alert severity="error"
                        action={can('requirement.analyze') && !req.is_locked ? (
                          <Button color="inherit" size="small" disabled={action.busy}
                            onClick={() => void action.run(() => endpoints.runAgent(req.id, 'requirement_analyst'), refresh)}>
                            Retry analysis
                          </Button>
                        ) : undefined}>
                        The analysis failed: {run.error}
                      </Alert>
                    )}
                    {run.status === 'failed' && <ActionError error={action.error} />}
                    {run.summary && run.status === 'succeeded' && <Typography sx={{ fontSize: 17 }}>{run.summary}</Typography>}
                    {run.status === 'succeeded' && (
                      <Grounding view={view} canRun={can('requirement.analyze') && !req.is_locked} busy={action.busy}
                        onRerun={() => void action.run(() => endpoints.runAgent(req.id, 'requirement_analyst'), refresh)} />
                    )}
                    {run.status === 'succeeded' && can('requirement.analyze') && !req.is_locked && (
                      <Stack direction="row" spacing={1} sx={{ mt: 1.5, alignItems: 'center', flexWrap: 'wrap' }}>
                        <Button variant="outlined" size="small" disabled={action.busy}
                          onClick={() => void action.run(() => endpoints.runAgent(req.id, 'requirement_analyst'), refresh)}>
                          Re-run analysis
                        </Button>
                        <Typography variant="caption" color="text.secondary">
                          Adds only new findings and questions; what is already here stays.
                        </Typography>
                      </Stack>
                    )}
                    {run.status === 'succeeded' && <ActionError error={action.error} />}
                    <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1.5 }}>
                      Suggestions only: nothing here is confirmed until a person reviews it.
                      {' '}{`Model ${run.model_id ?? 'unknown'}`} · prompt {run.prompt_version}
                    </Typography>
                  </CardContent>
                </Card>
                {!running && <Findings view={view} {...props} onChanged={refresh} />}
              </Stack>
            </Grid>
            <Grid size={{ xs: 12, lg: 4 }}>
              <Stack spacing={3}>
                <Profile view={view} />
                <DraftQuestions view={view} {...props} onAdded={refresh} />
              </Stack>
            </Grid>
          </Grid>
        );
      }}
    </Loadable>
  );
}
