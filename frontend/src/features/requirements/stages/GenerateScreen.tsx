import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Card from '@mui/material/Card';
import CardContent from '@mui/material/CardContent';
import Chip from '@mui/material/Chip';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import Grid from '@mui/material/Grid';
import LinearProgress from '@mui/material/LinearProgress';
import List from '@mui/material/List';
import ListItemButton from '@mui/material/ListItemButton';
import ListItemText from '@mui/material/ListItemText';
import MenuItem from '@mui/material/MenuItem';
import Stack from '@mui/material/Stack';
import Tab from '@mui/material/Tab';
import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableHead from '@mui/material/TableHead';
import TableRow from '@mui/material/TableRow';
import Tabs from '@mui/material/Tabs';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router';

import { endpoints } from '../../../shared/api/endpoints';
import type { Item, QualityReport } from '../../../shared/api/types';
import { useApi } from '../../../shared/api/useApi';
import { ActionError, Empty, Loadable, Section, StatusChip } from '../../../shared/ui/common';
import { humanize } from '../../../shared/ui/format';
import { useAction } from '../../../shared/ui/useAction';
import { useSession } from '../../session/useSession';
import type { TabProps } from '../shared';
import { EditItem } from './EditItem';
import { StageFooter } from './parts';
import { RequestedChanges } from './RequestedChanges';

const NFR_CATEGORIES = ['security', 'performance', 'availability', 'usability', 'compliance', 'audit', 'scalability', 'maintainability', 'data'];
const UNCONFIRMED = ['draft', 'ai_suggestion'];
const str = (v: unknown) => (typeof v === 'string' ? v : '');

interface Ctx {
  req: TabProps['req'];
  items: Item[];
  editable: boolean;
  canConfirm: boolean;
  /** Signed-in user: whoever started the AI run cannot confirm its suggestions (maker-checker). */
  meId?: string;
  refresh: () => void;
}

const ownRun = (item: Item, ctx: Ctx) => item.origin === 'ai' && item.created_by === ctx.meId;

function OwnRunHint() {
  return <Typography variant="caption" color="text.secondary">From your run: needs someone else</Typography>;
}

function ConfirmButton({ item, ctx, label = 'Mark as confirmed' }: { item: Item; ctx: Ctx; label?: string }) {
  const action = useAction();
  if (!ctx.canConfirm || !UNCONFIRMED.includes(item.confirmation_state)) return null;
  if (ownRun(item, ctx)) return <OwnRunHint />;
  return (
    <>
      <Button size="small" variant="outlined" disabled={action.busy}
        onClick={() => void action.run(() => endpoints.confirmItems(ctx.req.id, [item.id]), ctx.refresh)}>
        {label}
      </Button>
      <ActionError error={action.error} />
    </>
  );
}

function AddCriterion({ story, ctx }: { story: Item; ctx: Ctx }) {
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ given: '', when: '', then: '' });
  const action = useAction();
  return (
    <>
      <Button size="small" onClick={() => setOpen(true)}>Add criterion</Button>
      <Dialog open={open} onClose={() => setOpen(false)} fullWidth>
        <DialogTitle>Add acceptance criterion to {story.key}</DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ mt: 1 }}>
            {(['given', 'when', 'then'] as const).map((k) => (
              <TextField key={k} label={humanize(k)} value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} />
            ))}
            <ActionError error={action.error} />
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setOpen(false)}>Cancel</Button>
          <Button variant="contained" disabled={action.busy || !f.given || !f.when || !f.then}
            onClick={() => void action.run(() => endpoints.createItem(ctx.req.id, {
              item_type: 'acceptance_criterion', parent_id: story.id, title: f.then.slice(0, 200), body: f,
            }), () => { setOpen(false); setF({ given: '', when: '', then: '' }); ctx.refresh(); })}>
            Add
          </Button>
        </DialogActions>
      </Dialog>
    </>
  );
}

/** Mock 14: stories on the left, the selected story with its Given/When/Then table on the right. */
function Stories({ ctx }: { ctx: Ctx }) {
  const stories = ctx.items.filter((i) => i.item_type === 'user_story');
  const [selected, setSelected] = useState(stories[0]?.id);
  const story = stories.find((s) => s.id === selected) ?? stories[0];
  if (!story) return <Empty>No user stories yet. Use Regenerate to draft them from the consolidated answers.</Empty>;
  const criteria = ctx.items.filter((i) => i.item_type === 'acceptance_criterion' && i.parent_id === story.id);
  return (
    <Grid container spacing={2}>
      <Grid size={{ xs: 12, md: 4 }}>
        <List dense disablePadding aria-label="User stories">
          {stories.map((s) => (
            <ListItemButton key={s.id} selected={s.id === story.id} onClick={() => setSelected(s.id)}>
              <ListItemText primary={`${s.key} · ${s.title}`}
                secondary={`${ctx.items.filter((i) => i.parent_id === s.id).length} criteria · ${humanize(s.confirmation_state)}`} />
            </ListItemButton>
          ))}
        </List>
      </Grid>
      <Grid size={{ xs: 12, md: 8 }}>
        <Stack spacing={1.5}>
          <Stack direction="row" sx={{ alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
            <Typography variant="h3" component="h3" sx={{ flexGrow: 1 }}>{story.key} · {story.title}</Typography>
            <StatusChip value={story.confirmation_state} />
          </Stack>
          <Typography>
            <strong>As a</strong> {str(story.body.as_a)}, <strong>I want</strong> {str(story.body.i_want)}, <strong>so that</strong> {str(story.body.so_that)}.
          </Typography>
          <Table size="small" aria-label="Acceptance criteria">
            <TableHead>
              <TableRow><TableCell>ID</TableCell><TableCell>Given</TableCell><TableCell>When</TableCell><TableCell>Then</TableCell><TableCell>State</TableCell><TableCell /></TableRow>
            </TableHead>
            <TableBody>
              {criteria.length === 0 && <TableRow><TableCell colSpan={6}><Empty>No acceptance criteria yet.</Empty></TableCell></TableRow>}
              {criteria.map((c) => (
                <TableRow key={c.id}>
                  <TableCell>{c.key}</TableCell>
                  <TableCell>{str(c.body.given)}</TableCell>
                  <TableCell>{str(c.body.when)}</TableCell>
                  <TableCell>{str(c.body.then)}</TableCell>
                  <TableCell><StatusChip value={c.confirmation_state} /></TableCell>
                  <TableCell sx={{ whiteSpace: 'nowrap' }}>
                    {ctx.editable && <EditItem item={c} reqId={ctx.req.id} onDone={ctx.refresh} />}
                    <ConfirmButton item={c} ctx={ctx} label="Confirm" />
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          {story.sources.length > 0 && (
            <Typography variant="caption" color="text.secondary">
              Sources: {story.sources.map((s) => s.reference ?? humanize(s.source_type)).join(' · ')}
            </Typography>
          )}
          <Stack direction="row" spacing={1}>
            {ctx.editable && <EditItem item={story} reqId={ctx.req.id} onDone={ctx.refresh} label={`Edit ${story.key}`} variant="outlined" />}
            {ctx.editable && <AddCriterion story={story} ctx={ctx} />}
            <ConfirmButton item={story} ctx={ctx} />
          </Stack>
        </Stack>
      </Grid>
    </Grid>
  );
}

function AddNfr({ ctx }: { ctx: Ctx }) {
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ category: 'security', title: '', target: '' });
  const action = useAction();
  return (
    <>
      <Button variant="outlined" onClick={() => setOpen(true)}>Add NFR</Button>
      <Dialog open={open} onClose={() => setOpen(false)} fullWidth>
        <DialogTitle>Add non-functional requirement</DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ mt: 1 }}>
            <TextField select label="Category" value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })}>
              {NFR_CATEGORIES.map((c) => <MenuItem key={c} value={c}>{humanize(c)}</MenuItem>)}
            </TextField>
            <TextField label="Requirement" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} />
            <TextField label="Measurable target" placeholder="e.g. p95 < 2 s at 200 rps" value={f.target}
              onChange={(e) => setF({ ...f, target: e.target.value })} />
            <ActionError error={action.error} />
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setOpen(false)}>Cancel</Button>
          <Button variant="contained" disabled={action.busy || !f.title || !f.target}
            onClick={() => void action.run(() => endpoints.createItem(ctx.req.id, {
              item_type: 'nfr', title: f.title, body: { category: f.category, target: f.target },
            }), () => { setOpen(false); ctx.refresh(); })}>
            Add
          </Button>
        </DialogActions>
      </Dialog>
    </>
  );
}

/** Mock 15: NFR table and constraint cards. */
function Nfrs({ ctx }: { ctx: Ctx }) {
  const nfrs = ctx.items.filter((i) => i.item_type === 'nfr');
  const constraints = ctx.items.filter((i) => i.item_type === 'constraint');
  return (
    <Stack spacing={2}>
      <Table size="small" aria-label="Non-functional requirements">
        <TableHead>
          <TableRow><TableCell>ID</TableCell><TableCell>Category</TableCell><TableCell>Requirement</TableCell><TableCell>Target</TableCell><TableCell>Owner</TableCell><TableCell>State</TableCell><TableCell /></TableRow>
        </TableHead>
        <TableBody>
          {nfrs.length === 0 && <TableRow><TableCell colSpan={7}><Empty>No NFRs yet.</Empty></TableCell></TableRow>}
          {nfrs.map((n) => (
            <TableRow key={n.id}>
              <TableCell>{n.key}</TableCell>
              <TableCell>{humanize(str(n.body.category))}</TableCell>
              <TableCell>{n.title}</TableCell>
              <TableCell>{str(n.body.target)}</TableCell>
              <TableCell>{n.body.owner_role ? humanize(str(n.body.owner_role)) : '—'}</TableCell>
              <TableCell><StatusChip value={n.confirmation_state} /></TableCell>
              <TableCell><ConfirmButton item={n} ctx={ctx} label="Confirm" /></TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      <Typography variant="h3" component="h3">Constraints</Typography>
      {constraints.length === 0 ? <Empty>No constraints yet.</Empty> : (
        <Grid container spacing={1.5}>
          {constraints.map((c) => (
            <Grid key={c.id} size={{ xs: 12, md: 6 }}>
              <Card variant="outlined">
                <CardContent>
                  <Stack direction="row" sx={{ gap: 1, alignItems: 'center', mb: 0.5 }}>
                    <Chip size="small" label={humanize(str(c.body.category) || 'constraint')} />
                    <Typography variant="body2" sx={{ fontWeight: 600, flexGrow: 1 }}>{c.key} · {c.title}</Typography>
                    <StatusChip value={c.confirmation_state} />
                  </Stack>
                  {str(c.body.detail) && <Typography variant="body2" color="text.secondary">{str(c.body.detail)}</Typography>}
                  <Box sx={{ mt: 1 }}><ConfirmButton item={c} ctx={ctx} label="Confirm" /></Box>
                </CardContent>
              </Card>
            </Grid>
          ))}
        </Grid>
      )}
    </Stack>
  );
}

function EdgeCase({ item, ctx }: { item: Item; ctx: Ctx }) {
  const action = useAction();
  const decided = !UNCONFIRMED.includes(item.confirmation_state);
  return (
    <Card variant="outlined">
      <CardContent>
        <Stack direction="row" sx={{ gap: 1, alignItems: 'center' }}>
          <Typography variant="body2" sx={{ fontWeight: 600, flexGrow: 1 }}>{item.key} · {item.title}</Typography>
          {item.origin === 'ai' && <Chip size="small" color="secondary" variant="outlined" label="AI suggestion" />}
          {decided && <StatusChip value={item.confirmation_state} />}
        </Stack>
        <Typography variant="body2" color="text.secondary">{str(item.body.scenario)}</Typography>
        {str(item.body.expected_behaviour) && <Typography variant="body2">Expected: {str(item.body.expected_behaviour)}</Typography>}
        {!decided && ctx.canConfirm && ownRun(item, ctx) && <OwnRunHint />}
        {!decided && ctx.canConfirm && !ownRun(item, ctx) && (
          <Stack direction="row" spacing={1} sx={{ mt: 1 }}>
            <Button size="small" variant="outlined" disabled={action.busy}
              onClick={() => void action.run(() => endpoints.confirmItems(ctx.req.id, [item.id], 'Applies'), ctx.refresh)}>Applies</Button>
            <Button size="small" disabled={action.busy}
              onClick={() => void action.run(() => endpoints.rejectItems(ctx.req.id, [item.id], 'Not needed for this requirement'), ctx.refresh)}>Not needed</Button>
          </Stack>
        )}
        <ActionError error={action.error} />
      </CardContent>
    </Card>
  );
}

/** Items whose body is a single {detail}: each with its text, status and Confirm. */
function DetailList({ title, type, empty, ctx }: { title: string; type: string; empty: string; ctx: Ctx }) {
  const list = ctx.items.filter((i) => i.item_type === type);
  return (
    <Box>
      <Typography variant="h3" component="h3" gutterBottom>{title} · {list.length}</Typography>
      {list.length === 0 ? <Empty>{empty}</Empty> : (
        <List dense disablePadding aria-label={title}>
          {list.map((r) => (
            <ListItemButton key={r.id} disableRipple sx={{ cursor: 'default', gap: 1, alignItems: 'flex-start' }}>
              <ListItemText primary={`${r.key} · ${r.title}`}
                secondary={String(r.body.detail ?? '') || (r.section ? humanize(r.section) : undefined)} />
              <StatusChip value={r.confirmation_state} />
              <ConfirmButton item={r} ctx={ctx} label="Confirm" />
            </ListItemButton>
          ))}
        </List>
      )}
    </Box>
  );
}

/** Mock 16: functional requirements, business rules, assumptions, and AI edge cases a person
 * marks as applying or not needed. */
function Rules({ ctx }: { ctx: Ctx }) {
  const edges = ctx.items.filter((i) => i.item_type === 'edge_case' && i.confirmation_state !== 'rejected');
  return (
    <Grid container spacing={2}>
      <Grid size={{ xs: 12, md: 6 }}>
        <Stack spacing={2}>
          <DetailList title="Functional requirements" type="functional_requirement" empty="No functional requirements yet." ctx={ctx} />
          <DetailList title="Business rules" type="business_rule" empty="No rules yet." ctx={ctx} />
          <DetailList title="Assumptions" type="assumption" empty="No assumptions." ctx={ctx} />
        </Stack>
      </Grid>
      <Grid size={{ xs: 12, md: 6 }}>
        <Typography variant="h3" component="h3" gutterBottom>Edge cases · {edges.length}</Typography>
        <Stack spacing={1}>
          {edges.length === 0 ? <Empty>No edge cases yet.</Empty> : edges.map((e) => <EdgeCase key={e.id} item={e} ctx={ctx} />)}
        </Stack>
      </Grid>
    </Grid>
  );
}

/** Mock 17: latest score, change from the previous check, dimensions and issues to fix. */
function Quality({ reports, onRun }: { reports: QualityReport[]; onRun?: () => void }) {
  const [latest, previous] = reports;
  if (!latest) {
    return (
      <Stack spacing={1.5} sx={{ alignItems: 'flex-start' }}>
        <Typography color="text.secondary">
          No quality check yet. The Quality Checker scores completeness, clarity, testability, consistency, traceability
          and confirmation, and lists what to fix.
        </Typography>
        {onRun && <Button variant="contained" onClick={onRun}>Run quality check</Button>}
      </Stack>
    );
  }
  return (
    <Grid container spacing={2}>
      <Grid size={{ xs: 12, md: 4 }}>
        <Typography sx={{ fontSize: 48, fontWeight: 700 }} aria-label="Quality score">{latest.overall_score}</Typography>
        <Typography color="text.secondary">
          v{latest.version_label}{previous ? ` · ${latest.overall_score >= previous.overall_score ? 'up' : 'down'} from ${previous.overall_score}` : ''}
        </Typography>
        <Stack spacing={1} sx={{ mt: 2 }}>
          {latest.dimensions.map((d) => (
            <div key={d.name}>
              <Typography variant="body2">{humanize(d.name)} · {d.score}</Typography>
              <LinearProgress variant="determinate" value={d.score} aria-label={d.name} />
            </div>
          ))}
        </Stack>
      </Grid>
      <Grid size={{ xs: 12, md: 8 }}>
        <Typography variant="h3" component="h3" gutterBottom>Issues to fix · {latest.issues.length}</Typography>
        {latest.issues.length === 0 ? <Empty>No issues found.</Empty> : (
          <List dense disablePadding>
            {latest.issues.map((i, n) => (
              <ListItemButton key={n} disableRipple sx={{ cursor: 'default', gap: 1 }}>
                <Chip size="small" color={i.severity === 'high' ? 'error' : i.severity === 'medium' ? 'warning' : 'default'} label={humanize(i.severity)} />
                <ListItemText primary={i.text} secondary={i.item_key ?? undefined} />
              </ListItemButton>
            ))}
          </List>
        )}
      </Grid>
    </Grid>
  );
}

function Screen({ items, reports, refresh, ...props }: { items: Item[]; reports: QualityReport[]; refresh: () => void } & TabProps) {
  const { req, can, onChanged } = props;
  const navigate = useNavigate();
  const [tab, setTab] = useState('stories');
  const action = useAction();
  const editable = can('requirement.edit') && !req.is_locked && !['in_review', 'approved', 'rejected'].includes(req.status);
  const { me } = useSession();
  const ctx: Ctx = { req, items, editable, canConfirm: can('requirement.confirm') && editable, meId: me?.user.id, refresh };
  const count = (types: string[]) => items.filter((i) => types.includes(i.item_type) && i.confirmation_state !== 'rejected').length;
  const unconfirmed = items.filter((i) => UNCONFIRMED.includes(i.confirmation_state)).length;
  const latest = reports[0];
  const run = (agent: string) => void action.run(() => endpoints.runAgent(req.id, agent), refresh);
  return (
    <Stack spacing={2}>
      {req.status === 'changes_requested' && (
        <Alert severity="warning">A reviewer requested changes. Update the items, re-run the check and send for review again.</Alert>
      )}
      <Section title="Generated specification" action={editable && (
        <Stack direction="row" spacing={1} sx={{ flexWrap: 'wrap' }}>
          {can('requirement.analyze') && <Button disabled={action.busy} onClick={() => run('requirement_engineer')}>Regenerate</Button>}
          <AddNfr ctx={ctx} />
          {can('requirement.analyze') && <Button variant="outlined" disabled={action.busy} onClick={() => run('quality_checker')}>Re-run check</Button>}
        </Stack>
      )}>
        <Tabs value={tab} onChange={(_, v: string) => setTab(v)} aria-label="Specification parts" variant="scrollable" sx={{ mb: 2 }}>
          <Tab value="stories" label={`User stories · ${count(['user_story'])}`} />
          <Tab value="nfr" label={`NFRs & constraints · ${count(['nfr', 'constraint'])}`} />
          <Tab value="rules" label={`Requirements, rules & edge cases · ${count(['business_rule', 'functional_requirement', 'assumption', 'edge_case'])}`} />
          <Tab value="quality" label={`Quality · ${latest ? latest.overall_score : '—'}`} />
        </Tabs>
        {tab === 'stories' && <Stories ctx={ctx} />}
        {tab === 'nfr' && <Nfrs ctx={ctx} />}
        {tab === 'rules' && <Rules ctx={ctx} />}
        {tab === 'quality' && (
          <Quality reports={reports} onRun={editable && can('requirement.analyze') && !action.busy ? () => run('quality_checker') : undefined} />
        )}
      </Section>
      <ActionError error={action.error} />
      <StageFooter summary={unconfirmed > 0
        ? `${unconfirmed} item${unconfirmed === 1 ? '' : 's'} still need a person to confirm (whoever ran the AI cannot confirm its suggestions).`
        : 'All items are confirmed.'}>
        <Button onClick={() => navigate('?tab=consolidate')}>Back</Button>
        {editable && (
          <Button variant="contained" disabled={action.busy}
            onClick={() => void action.run(() => endpoints.sendForReview(req.id), () => { onChanged(); navigate('?tab=validate'); })}>
            Send for review
          </Button>
        )}
      </StageFooter>
    </Stack>
  );
}

/** Stage 6 (mocks 14–17): the generated specification in four parts. */
export function GenerateScreen(props: TabProps) {
  const [tick, setTick] = useState(0);
  const id = props.req.id;
  const state = useApi(async () => {
    const [items, reports, runs] = await Promise.all([endpoints.items(id), endpoints.quality(id), endpoints.agentRuns(id)]);
    return { items, reports, runs };
  }, `${id}|${tick}`);
  // While the AI is drafting (or checking), poll so the items appear when it finishes.
  const busy = (state.data?.runs ?? []).filter((r) => ['queued', 'running'].includes(r.status));
  const running = busy.length > 0;
  useEffect(() => {
    if (!running) return;
    const t = window.setTimeout(() => setTick((n) => n + 1), 1500);
    return () => window.clearTimeout(t);
  }, [running, tick]);
  const engineer = (state.data?.runs ?? []).find((r) => r.agent_key === 'requirement_engineer');
  return (
    <Loadable state={state}>
      {({ items, reports }) => (
        <Stack spacing={2}>
          {busy.some((r) => r.agent_key === 'requirement_engineer') && (
            <Alert severity="info" icon={false} role="status">
              <Typography variant="body2" sx={{ mb: 1 }}>
                The Requirement Engineer is drafting the specification from the confirmed answers. This usually takes 10 to 30 seconds; items appear here when it finishes.
              </Typography>
              <LinearProgress aria-label="AI is drafting the specification" />
            </Alert>
          )}
          {busy.some((r) => r.agent_key === 'quality_checker') && (
            <Alert severity="info" icon={false} role="status">
              <Typography variant="body2" sx={{ mb: 1 }}>The Quality Checker is scoring the specification.</Typography>
              <LinearProgress aria-label="AI is checking quality" />
            </Alert>
          )}
          {!running && engineer?.status === 'failed' && (
            <Alert severity="error">Generating the specification failed: {engineer.error}. Use Regenerate to try again.</Alert>
          )}
          {!running && engineer?.status === 'succeeded' && engineer.summary && (
            <Alert severity="success" icon={false}>{engineer.summary}{engineer.model_id ? ` · Model ${engineer.model_id}` : ''}</Alert>
          )}
          <RequestedChanges req={props.req} can={props.can} />
          <Screen items={items} reports={reports} refresh={() => setTick((t) => t + 1)} {...props} />
        </Stack>
      )}
    </Loadable>
  );
}
