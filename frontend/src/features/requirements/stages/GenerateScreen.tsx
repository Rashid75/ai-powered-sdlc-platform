import ExpandMore from '@mui/icons-material/ExpandMore';
import SearchOutlined from '@mui/icons-material/SearchOutlined';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Card from '@mui/material/Card';
import CardContent from '@mui/material/CardContent';
import Checkbox from '@mui/material/Checkbox';
import Chip from '@mui/material/Chip';
import CircularProgress from '@mui/material/CircularProgress';
import Collapse from '@mui/material/Collapse';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import Grid from '@mui/material/Grid';
import InputAdornment from '@mui/material/InputAdornment';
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
import type { Confirmation, Item, QualityReport, Question } from '../../../shared/api/types';
import { useApi } from '../../../shared/api/useApi';
import { ActionError, Empty, Loadable, Section, StatusChip } from '../../../shared/ui/common';
import { humanize } from '../../../shared/ui/format';
import { useAction } from '../../../shared/ui/useAction';
import { useSession } from '../../session/useSession';
import type { TabProps } from '../shared';
import { emptyReason } from '../emptyReason';
import { EditObjective } from '../EditObjective';
import { EditItem } from './EditItem';
import { StageFooter } from './parts';
import { RequestedChanges } from './RequestedChanges';

const NFR_CATEGORIES = ['security', 'performance', 'availability', 'usability', 'compliance', 'audit', 'scalability', 'maintainability', 'data'];
const UNCONFIRMED = ['draft', 'ai_suggestion'];
const str = (v: unknown) => (typeof v === 'string' ? v : '');

interface Ctx {
  req: TabProps['req'];
  /** Set once the AI has drafted the specification: used to say why a part is still empty. */
  questions?: Question[];
  items: Item[];
  editable: boolean;
  canConfirm: boolean;
  /** Signed-in user: whoever started the AI run cannot confirm its suggestions (maker-checker). */
  meId?: string;
  refresh: () => void;
}

const ownRun = (item: Item, ctx: Ctx) => item.origin === 'ai' && item.created_by === ctx.meId;

/** An empty part of the specification: what is missing and the likely reason, with the questions
 * to open. */
function NoItems({ type, ctx, children }: { type: string; ctx: Ctx; children: string }) {
  const navigate = useNavigate();
  if (!ctx.questions) return <Empty>{children}</Empty>;
  const why = emptyReason(type, ctx.questions);
  return (
    <Box sx={{ py: 1 }}>
      <Typography color="text.secondary">{children}</Typography>
      <Typography variant="body2" color="text.secondary"><strong>Likely reason:</strong> {why.text}</Typography>
      {why.questions.map((q) => (
        <Button key={q.id} size="small" sx={{ mt: 0.5, mr: 1 }} onClick={() => navigate(`?tab=discovery&q=${q.id}`)}>Open {q.key}</Button>
      ))}
    </Box>
  );
}

function OwnRunHint() {
  return <Typography variant="caption" color="text.secondary">From your run: needs someone else</Typography>;
}

const pendingOf = (items: Item[]) => items.filter((i) => UNCONFIRMED.includes(i.confirmation_state));

/** One line of what an item says, so it can be checked without opening its tab. */
function itemText(i: Item): string {
  const b = i.body;
  if (i.item_type === 'user_story') return `As a ${str(b.as_a)}, I want ${str(b.i_want)}, so that ${str(b.so_that)}.`;
  if (i.item_type === 'acceptance_criterion') return `Given ${str(b.given)}, when ${str(b.when)}, then ${str(b.then)}.`;
  if (i.item_type === 'nfr') return str(b.target) ? `Target: ${str(b.target)}` : '';
  if (i.item_type === 'edge_case') return [str(b.scenario), str(b.expected_behaviour) && `Expected: ${str(b.expected_behaviour)}`].filter(Boolean).join(' ');
  return str(b.detail);
}

/** Every item still to confirm, grouped as on the tabs: read, tick, confirm. Items from the
 * signed-in person's own AI run are shown but cannot be ticked (maker-checker). */
function ConfirmDialog({ open, onClose, ctx }: { open: boolean; onClose: () => void; ctx: Ctx }) {
  return (
    <Dialog open={open} onClose={onClose} fullWidth maxWidth="md" aria-labelledby="confirm-items-title">
      {/* Mounted only while open, so each opening starts with every item the person can confirm ticked. */}
      {open && <ConfirmList onClose={onClose} ctx={ctx} />}
    </Dialog>
  );
}

/** Groups in the order of the tabs. Acceptance criteria sit under their story. */
const GROUPS: [string, string[]][] = [
  ['Acceptance criteria', ['acceptance_criterion']],
  ['NFRs', ['nfr']],
  ['Constraints', ['constraint']],
  ['Functional requirements', ['functional_requirement']],
  ['Business rules', ['business_rule']],
  ['Assumptions', ['assumption']],
  ['Edge cases', ['edge_case']],
];

function ItemDetail({ item }: { item: Item }) {
  const b = item.body;
  if (item.item_type === 'acceptance_criterion') {
    return (
      <Box component="dl" sx={{ m: 0, display: 'grid', gridTemplateColumns: 'auto 1fr', columnGap: 1, '& dt': { fontWeight: 600 }, '& dd': { m: 0 } }}>
        {(['given', 'when', 'then'] as const).map((k) => [<dt key={k}>{humanize(k)}</dt>, <dd key={`${k}v`}>{str(b[k])}</dd>])}
      </Box>
    );
  }
  const text = itemText(item);
  return text ? <>{text}</> : null;
}

function ConfirmRow({ item, ctx, picked, toggle, nested = false }: { item: Item; ctx: Ctx; picked: boolean; toggle: (id: string) => void; nested?: boolean }) {
  const own = ownRun(item, ctx);
  return (
    <Box component="label" sx={{
      display: 'flex', gap: 1, alignItems: 'flex-start', p: 1.25, ml: nested ? 4 : 0, border: 1, borderRadius: 1.5,
      borderColor: picked ? 'primary.main' : 'divider', bgcolor: picked ? 'action.hover' : 'background.paper',
      cursor: own ? 'default' : 'pointer', opacity: own ? 0.7 : 1,
    }}>
      <Checkbox size="small" checked={picked} disabled={own} onChange={() => toggle(item.id)} sx={{ p: 0.25 }}
        slotProps={{ input: { 'aria-label': `Confirm ${item.key}` } }} />
      <Box sx={{ minWidth: 0, flexGrow: 1 }}>
        <Stack direction="row" sx={{ gap: 1, alignItems: 'center', flexWrap: 'wrap', mb: 0.25 }}>
          <Chip size="small" variant="outlined" label={item.key} />
          <Typography variant="body2" sx={{ fontWeight: 600 }}>{item.title}</Typography>
          {own && <Chip size="small" color="warning" variant="outlined" label="From your AI run: needs someone else" />}
        </Stack>
        <Typography variant="body2" color="text.secondary" component="div"><ItemDetail item={item} /></Typography>
      </Box>
    </Box>
  );
}

/** Above this many items the groups start closed, so a large specification stays readable. */
const OPEN_UP_TO = 8;

interface Group { key: string; name: string; rows: Item[]; criteria: Map<string, Item[]> }

function ConfirmGroup({ group, ctx, picked, toggle, setMany, open, onToggle }: {
  group: Group; ctx: Ctx; picked: string[]; toggle: (id: string) => void; setMany: (ids: string[], on: boolean) => void;
  open: boolean; onToggle: () => void;
}) {
  const all = group.rows.flatMap((r) => [r, ...(group.criteria.get(r.id) ?? [])]).filter((i) => pendingOf([i]).length > 0);
  const ids = all.filter((i) => !ownRun(i, ctx)).map((i) => i.id);
  const on = ids.filter((id) => picked.includes(id)).length;
  const headId = `group-${group.key}`;
  return (
    <Box component="section" aria-labelledby={headId}>
      <Stack direction="row" sx={{ alignItems: 'center', gap: 1, pb: 0.5, borderBottom: 1, borderColor: 'divider' }}>
        <Checkbox size="small" sx={{ p: 0.25 }} disabled={ids.length === 0}
          checked={ids.length > 0 && on === ids.length} indeterminate={on > 0 && on < ids.length}
          onChange={() => setMany(ids, on < ids.length)} slotProps={{ input: { 'aria-label': `Select all ${group.name}` } }} />
        <Button onClick={onToggle} aria-expanded={open} aria-controls={`${headId}-rows`} color="inherit"
          endIcon={<ExpandMore sx={{ transform: open ? 'rotate(180deg)' : 'none', transition: 'transform .2s' }} />}
          sx={{ flexGrow: 1, justifyContent: 'space-between', textTransform: 'none', px: 0.5 }}>
          <Typography id={headId} variant="h3" component="h3">{group.name}</Typography>
          <Typography variant="caption" color="text.secondary" component="span" sx={{ ml: 'auto', mr: 1 }}>
            {on} of {all.length} selected
          </Typography>
        </Button>
      </Stack>
      <Collapse in={open} id={`${headId}-rows`} unmountOnExit>
        <Stack spacing={1} sx={{ mt: 1 }}>
          {group.rows.map((r) => (
            <Stack key={r.id} spacing={1}>
              {pendingOf([r]).length > 0
                ? <ConfirmRow item={r} ctx={ctx} picked={picked.includes(r.id)} toggle={toggle} />
                : <Typography variant="body2" sx={{ fontWeight: 600 }}>{r.key} · {r.title} (already confirmed)</Typography>}
              {(group.criteria.get(r.id) ?? []).map((c) => (
                <ConfirmRow key={c.id} item={c} ctx={ctx} picked={picked.includes(c.id)} toggle={toggle} nested />
              ))}
            </Stack>
          ))}
        </Stack>
      </Collapse>
    </Box>
  );
}

function ConfirmList({ onClose, ctx }: { onClose: () => void; ctx: Ctx }) {
  const pending = pendingOf(ctx.items);
  const mine = pending.filter((i) => !ownRun(i, ctx));
  const [picked, setPicked] = useState<string[]>(() => mine.map((i) => i.id));
  const [query, setQuery] = useState('');
  const [toggled, setToggled] = useState<string[]>([]);
  const action = useAction();
  const toggle = (id: string) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));
  const setMany = (ids: string[], on: boolean) => setPicked((p) => (on ? [...new Set([...p, ...ids])] : p.filter((x) => !ids.includes(x))));
  const q = query.trim().toLowerCase();
  const matches = (i: Item) => !q || [i.key, i.title, itemText(i)].join(' ').toLowerCase().includes(q);
  const shown = pending.filter(matches);
  const pendingCriteria = (storyId: string) => shown.filter((c) => c.item_type === 'acceptance_criterion' && c.parent_id === storyId);
  // Stories (pending, or confirmed with pending criteria) carry their criteria; the rest group by type.
  const stories = ctx.items.filter((s) => s.item_type === 'user_story'
    && ((pending.includes(s) && matches(s)) || pendingCriteria(s.id).length > 0));
  const nested = new Set(stories.map((s) => s.id));
  const groups: Group[] = [];
  if (stories.length) {
    groups.push({ key: 'stories', name: 'User stories and acceptance criteria', rows: stories,
      criteria: new Map(stories.map((s) => [s.id, pendingCriteria(s.id)])) });
  }
  for (const [name, types] of GROUPS) {
    const rows = shown.filter((i) => types.includes(i.item_type) && i.item_type !== 'user_story'
      && !(i.item_type === 'acceptance_criterion' && i.parent_id && nested.has(i.parent_id)));
    if (rows.length) groups.push({ key: types[0] ?? name, name, rows, criteria: new Map() });
  }
  // Small lists start open; large ones closed. A search opens every group with a match.
  const openByDefault = q !== '' || pending.length <= OPEN_UP_TO;
  const isOpen = (key: string) => openByDefault !== toggled.includes(key);
  const flip = (key: string) => setToggled((t) => (t.includes(key) ? t.filter((x) => x !== key) : [...t, key]));
  return (
    <>
      <DialogTitle id="confirm-items-title">Confirm the generated items</DialogTitle>
      <DialogContent dividers>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
          Read each item. Confirming says it is right and can go to sign-off. If one is wrong, untick it, close this and edit it on its tab first.
        </Typography>
        {pending.length > OPEN_UP_TO && (
          <TextField size="small" fullWidth label="Find items" placeholder="Key or text, e.g. NFR-001 or audit" value={query}
            onChange={(e) => setQuery(e.target.value)} sx={{ mb: 2 }}
            slotProps={{ input: { startAdornment: <InputAdornment position="start"><SearchOutlined fontSize="small" /></InputAdornment> } }} />
        )}
        <Stack spacing={2}>
          {groups.length === 0 && <Empty>No items match "{query}".</Empty>}
          {groups.map((g) => (
            <ConfirmGroup key={g.key} group={g} ctx={ctx} picked={picked} toggle={toggle} setMany={setMany}
              open={isOpen(g.key)} onToggle={() => flip(g.key)} />
          ))}
        </Stack>
        <ActionError error={action.error} />
      </DialogContent>
      <DialogActions sx={{ justifyContent: 'space-between', px: 3 }}>
        <Typography variant="body2" color="text.secondary">{picked.length} of {mine.length} selected</Typography>
        <Stack direction="row" spacing={1}>
          <Button onClick={() => setPicked(picked.length === mine.length ? [] : mine.map((i) => i.id))}>
            {picked.length === mine.length ? 'Clear all' : 'Select all'}
          </Button>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="contained" disabled={action.busy || picked.length === 0}
            onClick={() => void action.run(() => endpoints.confirmItems(ctx.req.id, picked), () => { onClose(); ctx.refresh(); })}>
            Confirm ({picked.length})
          </Button>
        </Stack>
      </DialogActions>
    </>
  );
}

const roleList = (roles: string[]) => roles.map((r) => humanize(r).toLowerCase()).join(', ');

/** The guide at the top of Generate: how far confirmation is, the quality score against the
 * minimum, who has to act, and the one button that moves it on. */
function NextStep({ ctx, conf, latest, onConfirm }: { ctx: Ctx; conf: Confirmation; latest?: QualityReport; onConfirm: () => void }) {
  const pending = pendingOf(ctx.items);
  const done = conf.total - conf.pending;
  const mine = ctx.canConfirm && pending.some((i) => !ownRun(i, ctx));
  const ranAll = pending.length > 0 && pending.every((i) => ownRun(i, ctx));
  const others = conf.people.filter((p) => p.user_id !== ctx.meId);
  const score = latest?.overall_score;
  const scoreOk = score !== undefined && score >= conf.min_quality_score;
  if (conf.total === 0) return null;
  const ready = conf.pending === 0 && scoreOk;
  return (
    <Card variant="outlined" sx={{ borderColor: ready ? 'success.main' : 'primary.main' }} aria-label="Next step">
      <CardContent>
        <Typography variant="h3" component="h2" gutterBottom>
          {ready ? 'Ready for review' : conf.pending > 0 ? 'Next step: confirm the generated items' : 'Next step: run the quality check'}
        </Typography>
        <Grid container spacing={2} sx={{ mb: 1.5 }}>
          <Grid size={{ xs: 12, md: 6 }}>
            <Typography variant="body2">Items confirmed · {done} of {conf.total}</Typography>
            <LinearProgress variant="determinate" value={(100 * done) / conf.total} aria-label="Items confirmed"
              color={conf.pending === 0 ? 'success' : 'primary'} />
          </Grid>
          <Grid size={{ xs: 12, md: 6 }}>
            <Typography variant="body2">
              Quality score · {score ?? 'not checked'} (sign-off needs {conf.min_quality_score})
            </Typography>
            <LinearProgress variant="determinate" value={score ?? 0} aria-label="Quality score against minimum"
              color={scoreOk ? 'success' : 'warning'} />
          </Grid>
        </Grid>
        {ready && <Typography variant="body2">Every item is confirmed and the quality score is high enough. Send it for review.</Typography>}
        {conf.pending > 0 && (
          <Stack spacing={0.5}>
            <Typography variant="body2">
              The AI wrote these items; a person checks each one before sign-off. Confirmation scores 0 until they are confirmed.
            </Typography>
            {ranAll && <Typography variant="body2">You ran the AI, so you cannot confirm its suggestions.</Typography>}
            {others.length > 0 ? (
              <Typography variant="body2">
                <strong>{mine ? 'You, or also' : 'Who can confirm'}:</strong>{' '}
                {others.map((p) => `${p.name} (${roleList(p.roles)})`).join(', ')}
                {!mine && '. They see it in My tasks.'}
              </Typography>
            ) : !mine && (
              <Typography variant="body2" color="warning.main">
                Nobody on the project can confirm these yet: add a product owner or subject-matter expert to the project.
              </Typography>
            )}
          </Stack>
        )}
        {conf.pending === 0 && !scoreOk && (
          <Typography variant="body2">Every item is confirmed. Press <strong>Re-run check</strong> to score the specification.</Typography>
        )}
        {mine && (
          <Button variant="contained" sx={{ mt: 1.5 }} onClick={onConfirm}>Review and confirm items ({pending.filter((i) => !ownRun(i, ctx)).length})</Button>
        )}
      </CardContent>
    </Card>
  );
}

/** The item types each tab shows. */
const TAB_TYPES: Record<string, string[]> = {
  stories: ['user_story', 'acceptance_criterion'],
  nfr: ['nfr', 'constraint'],
  rules: ['business_rule', 'functional_requirement', 'assumption', 'edge_case'],
};

/** Confirms every pending item on one tab at once, leaving out those from the person's own AI run. */
function ConfirmAll({ types, ctx }: { types: string[]; ctx: Ctx }) {
  const action = useAction();
  const pending = pendingOf(ctx.items).filter((i) => types.includes(i.item_type));
  const ids = pending.filter((i) => !ownRun(i, ctx)).map((i) => i.id);
  if (!ctx.canConfirm || pending.length === 0) return null;
  const skipped = pending.length - ids.length;
  return (
    <Stack direction="row" sx={{ alignItems: 'center', gap: 1.5, mb: 2, p: 1.25, borderRadius: 1.5, bgcolor: 'action.hover', flexWrap: 'wrap' }}>
      <Typography variant="body2" sx={{ flexGrow: 1 }}>
        {ids.length > 0
          ? `${ids.length} item${ids.length === 1 ? '' : 's'} on this tab to confirm. Read them first: confirming says they are right.`
          : 'Every item left on this tab is from your AI run: someone else confirms it.'}
        {ids.length > 0 && skipped > 0 && ` ${skipped} from your own AI run stay for someone else.`}
      </Typography>
      {ids.length > 0 && (
        <Button variant="contained" size="small" disabled={action.busy}
          onClick={() => void action.run(() => endpoints.confirmItems(ctx.req.id, ids), ctx.refresh)}>
          Confirm all ({ids.length})
        </Button>
      )}
      <ActionError error={action.error} />
    </Stack>
  );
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

const criteriaCount = (n: number) => `${n} acceptance ${n === 1 ? 'criterion' : 'criteria'}`;

/** Mock 14: stories on the left, the selected story with its Given/When/Then table on the right. */
function Stories({ ctx }: { ctx: Ctx }) {
  const stories = ctx.items.filter((i) => i.item_type === 'user_story');
  const [selected, setSelected] = useState(stories[0]?.id);
  const story = stories.find((s) => s.id === selected) ?? stories[0];
  if (!story) return <Empty>No user stories yet. Use Regenerate to draft them from the consolidated answers.</Empty>;
  const criteria = ctx.items.filter((i) => i.item_type === 'acceptance_criterion' && i.parent_id === story.id);
  return (
    <Grid container spacing={2}>
      <Grid size={{ xs: 12, lg: 4 }}>
        <List dense disablePadding aria-label="User stories">
          {stories.map((s) => (
            <ListItemButton key={s.id} selected={s.id === story.id} onClick={() => setSelected(s.id)}>
              <ListItemText primary={`${s.key} · ${s.title}`}
                secondary={`${criteriaCount(ctx.items.filter((i) => i.item_type === 'acceptance_criterion' && i.parent_id === s.id).length)} · ${humanize(s.confirmation_state)}`} />
            </ListItemButton>
          ))}
        </List>
      </Grid>
      <Grid size={{ xs: 12, lg: 8 }}>
        <Stack spacing={1.5}>
          <Stack direction="row" sx={{ alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
            <Typography variant="h3" component="h3" sx={{ flexGrow: 1 }}>{story.key} · {story.title}</Typography>
            <StatusChip value={story.confirmation_state} />
          </Stack>
          <Typography>
            <strong>As a</strong> {str(story.body.as_a)}, <strong>I want</strong> {str(story.body.i_want)}, <strong>so that</strong> {str(story.body.so_that)}.
          </Typography>
          <Typography variant="h3" component="h4" sx={{ pt: 1 }}>Acceptance criteria · {criteria.length}</Typography>
          {/* On a narrow screen the table scrolls inside its own box instead of widening the card. */}
          <Box sx={{ overflowX: 'auto' }}>
            <Table size="small" aria-label="Acceptance criteria" sx={{ minWidth: 640, '& td': { verticalAlign: 'top' } }}>
              <TableHead>
                <TableRow><TableCell>ID</TableCell><TableCell>Given</TableCell><TableCell>When</TableCell><TableCell>Then</TableCell><TableCell>State</TableCell><TableCell /></TableRow>
              </TableHead>
              <TableBody>
                {criteria.length === 0 && <TableRow><TableCell colSpan={6}><NoItems type="acceptance_criterion" ctx={ctx}>No acceptance criteria yet.</NoItems></TableCell></TableRow>}
                {criteria.map((c) => (
                  <TableRow key={c.id}>
                    <TableCell sx={{ whiteSpace: 'nowrap' }}>{c.key}</TableCell>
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
          </Box>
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
          {nfrs.length === 0 && <TableRow><TableCell colSpan={7}><NoItems type="nfr" ctx={ctx}>No NFRs yet.</NoItems></TableCell></TableRow>}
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
      {constraints.length === 0 ? <NoItems type="constraint" ctx={ctx}>No constraints yet.</NoItems> : (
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
  const storyOf = (i: Item) => ctx.items.find((s) => s.id === i.parent_id && s.item_type === 'user_story');
  return (
    <Box>
      <Typography variant="h3" component="h3" gutterBottom>{title} · {list.length}</Typography>
      {list.length === 0 ? (type === 'assumption' ? <Empty>{empty}</Empty> : <NoItems type={type} ctx={ctx}>{empty}</NoItems>) : (
        <List dense disablePadding aria-label={title}>
          {list.map((r) => (
            <ListItemButton key={r.id} disableRipple sx={{ cursor: 'default', gap: 1, alignItems: 'flex-start' }}>
              <ListItemText primary={`${r.key} · ${r.title}${storyOf(r) ? ` (for ${storyOf(r)?.key})` : ''}`}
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
  const live = ctx.items.filter((i) => i.confirmation_state !== 'rejected');
  const functions = live.filter((i) => i.item_type === 'functional_requirement');
  // When there are none at all, the empty list below says why.
  const bare = functions.length === 0 ? [] : live.filter((s) => s.item_type === 'user_story' && !functions.some((f) => f.parent_id === s.id)).map((s) => s.key);
  const edges = ctx.items.filter((i) => i.item_type === 'edge_case' && i.confirmation_state !== 'rejected');
  return (
    <Grid container spacing={2}>
      <Grid size={{ xs: 12, md: 6 }}>
        <Stack spacing={2}>
          {bare.length > 0 && (
            <Alert severity="info">
              No functional requirement is linked to {bare.join(', ')}. Press Regenerate to add {bare.length === 1 ? 'it' : 'them'}, or add one yourself.
            </Alert>
          )}
          <DetailList title="Functional requirements" type="functional_requirement" empty="No functional requirements yet." ctx={ctx} />
          <DetailList title="Business rules" type="business_rule" empty="No rules yet." ctx={ctx} />
          <DetailList title="Assumptions" type="assumption" empty="No assumptions." ctx={ctx} />
        </Stack>
      </Grid>
      <Grid size={{ xs: 12, md: 6 }}>
        <Typography variant="h3" component="h3" gutterBottom>Edge cases · {edges.length}</Typography>
        <Stack spacing={1}>
          {edges.length === 0 ? <NoItems type="edge_case" ctx={ctx}>No edge cases yet.</NoItems> : edges.map((e) => <EdgeCase key={e.id} item={e} ctx={ctx} />)}
        </Stack>
      </Grid>
    </Grid>
  );
}

/** Mock 17: latest score, change from the previous check, dimensions and issues to fix. */
function Checking() {
  return (
    <Stack spacing={0.75} sx={{ mb: 2 }} role="status">
      <LinearProgress aria-label="Quality check running" />
      <Typography variant="body2" color="text.secondary">
        The Quality Checker is scoring the specification. This usually takes 10 to 30 seconds; the new score appears here.
      </Typography>
    </Stack>
  );
}

/** An issue about the business objective: the quality check words it freely, so match the phrase. */
const OBJECTIVE = /business objective|business goal/i;

function Quality({ reports, onRun, ctx, onConfirm, onReqChanged, checking = false }: {
  reports: QualityReport[]; onRun?: () => void; ctx: Ctx; onConfirm?: () => void; onReqChanged: () => void; checking?: boolean;
}) {
  const pending = pendingOf(ctx.items).length;
  const [latest, previous] = reports;
  if (!latest) {
    return (
      <Stack spacing={1.5} sx={{ alignItems: 'flex-start' }}>
        {checking && <Box sx={{ width: '100%' }}><Checking /></Box>}
        <Typography color="text.secondary">
          No quality check yet. The Quality Checker scores completeness, clarity, testability, consistency, traceability
          and confirmation, and lists what to fix.
        </Typography>
        {onRun && (
          <Button variant="contained" onClick={onRun} disabled={checking}
            startIcon={checking ? <CircularProgress size={16} color="inherit" /> : undefined}>
            {checking ? 'Checking…' : 'Run quality check'}
          </Button>
        )}
      </Stack>
    );
  }
  return (
    <>
    {checking && <Checking />}
    {/* The previous result stays visible, faded, until the new one arrives. */}
    <Grid container spacing={2} sx={{ opacity: checking ? 0.5 : 1, transition: 'opacity .2s' }}>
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
        {pending > 0 && (
          <Alert severity="warning" sx={{ mb: 1 }}
            action={onConfirm ? <Button color="inherit" size="small" onClick={onConfirm}>Confirm items</Button> : undefined}>
            {pending} item{pending === 1 ? ' is' : 's are'} not confirmed yet, so Confirmation scores 0. Confirm them, then re-run the check.
          </Alert>
        )}
        {latest.issues.length === 0 ? <Empty>No issues found.</Empty> : (
          <List dense disablePadding>
            {latest.issues.map((i, n) => (
              <ListItemButton key={n} disableRipple sx={{ cursor: 'default', gap: 1 }}>
                <Chip size="small" color={i.severity === 'high' ? 'error' : i.severity === 'medium' ? 'warning' : 'default'} label={humanize(i.severity)} />
                <ListItemText primary={i.text} secondary={i.item_key ?? undefined} />
                {(() => {
                  if (!i.item_key && OBJECTIVE.test(i.text) && ctx.editable) {
                    return (
                      <Box sx={{ flexShrink: 0, '& button': { whiteSpace: 'nowrap' } }}>
                        <EditObjective req={ctx.req} onSaved={onReqChanged} variant="outlined" />
                      </Box>
                    );
                  }
                  const item = i.item_key ? ctx.items.find((x) => x.key === i.item_key) : undefined;
                  return ctx.editable && item
                    ? <Box sx={{ flexShrink: 0, "& button": { whiteSpace: "nowrap" } }}><EditItem item={item} reqId={ctx.req.id} onDone={ctx.refresh} label={`Edit ${item.key}`} variant="outlined" /></Box>
                    : null;
                })()}
              </ListItemButton>
            ))}
          </List>
        )}
      </Grid>
    </Grid>
    </>
  );
}

function Screen({ items, reports, conf, questions, refresh, checking: running = false, ...props }: {
  items: Item[]; questions?: Question[]; reports: QualityReport[]; conf?: Confirmation; refresh: () => void; checking?: boolean;
} & TabProps) {
  const { req, can, onChanged, noReviewer = false } = props;
  const navigate = useNavigate();
  const [tab, setTab] = useState('stories');
  const action = useAction();
  const editable = can('requirement.edit') && !req.is_locked && !['in_review', 'approved', 'rejected'].includes(req.status);
  const { me } = useSession();
  const ctx: Ctx = { req, items, questions, editable, canConfirm: can('requirement.confirm') && editable, meId: me?.user.id, refresh };
  const unconfirmed = items.filter((i) => UNCONFIRMED.includes(i.confirmation_state)).length;
  const [confirming, setConfirming] = useState(false);
  const canConfirmSome = ctx.canConfirm && pendingOf(items).some((i) => !ownRun(i, ctx));
  const openConfirm = canConfirmSome ? () => setConfirming(true) : undefined;
  const latest = reports[0];
  // From the click until the run finishes: starting it, then the run polling as queued or running.
  const [starting, setStarting] = useState(false);
  const run = (agent: string) => {
    if (agent === 'quality_checker') { setStarting(true); setTab('quality'); }
    void action.run(() => endpoints.runAgent(req.id, agent).finally(() => setStarting(false)), refresh);
  };
  const checking = running || starting;
  return (
    <Stack spacing={2}>
      {req.status === 'changes_requested' && (
        <Alert severity="warning">
          {me?.user.id === req.owner_id
            ? 'A reviewer requested changes. Update the items, re-run the check and send for review again.'
            : `A reviewer requested changes. ${req.owner_name ?? 'The owner'} updates the items and sends it for review again.`}
        </Alert>
      )}
      {conf && <NextStep ctx={ctx} conf={conf} latest={latest} onConfirm={() => setConfirming(true)} />}
      <ConfirmDialog open={confirming} onClose={() => setConfirming(false)} ctx={ctx} />
      <Section title="Generated specification" action={editable && (
        <Stack direction="row" spacing={1} sx={{ flexWrap: 'wrap' }}>
          {can('requirement.analyze') && <Button disabled={action.busy} onClick={() => run('requirement_engineer')}>Regenerate</Button>}
          <AddNfr ctx={ctx} />
          {can('requirement.analyze') && (
            <Button variant="outlined" disabled={action.busy || checking} onClick={() => run('quality_checker')}
              startIcon={checking ? <CircularProgress size={16} color="inherit" /> : undefined}>
              {checking ? 'Checking…' : 'Re-run check'}
            </Button>
          )}
        </Stack>
      )}>
        <Tabs value={tab} onChange={(_, v: string) => setTab(v)} aria-label="Specification parts" variant="scrollable" sx={{ mb: 2 }}>
          <Tab value="stories" label="User stories" />
          <Tab value="nfr" label="NFRs & constraints" />
          <Tab value="rules" label="Requirements, rules & edge cases" />
          <Tab value="quality" label="Quality" />
        </Tabs>
        {TAB_TYPES[tab] && <ConfirmAll key={tab} types={TAB_TYPES[tab]} ctx={ctx} />}
        {tab === 'stories' && <Stories ctx={ctx} />}
        {tab === 'nfr' && <Nfrs ctx={ctx} />}
        {tab === 'rules' && <Rules ctx={ctx} />}
        {tab === 'quality' && (
          <Quality reports={reports} ctx={ctx} onConfirm={openConfirm} checking={checking} onReqChanged={onChanged}
            onRun={editable && can('requirement.analyze') ? () => run('quality_checker') : undefined} />
        )}
      </Section>
      <ActionError error={action.error} />
      <StageFooter summary={noReviewer ? 'Nobody can review this yet. The warning at the top of the page says how to fix it.' : unconfirmed > 0
        ? `${unconfirmed} item${unconfirmed === 1 ? '' : 's'} still need a person to confirm before sign-off (whoever ran the AI cannot confirm its suggestions).`
        : 'All items are confirmed.'}>
        <Button onClick={() => navigate('?tab=consolidate')}>Back</Button>
        {editable && (
          <Button variant="contained" disabled={action.busy || noReviewer}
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
  // Loaded on its own: if it fails, the screen still works without the guide.
  const conf = useApi(() => endpoints.confirmation(id), `${id}|${tick}`);
  const questions = useApi(() => endpoints.questions(id), id);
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
          {!running && engineer?.status === 'failed' && (
            <Alert severity="error">Generating the specification failed: {engineer.error}. Use Regenerate to try again.</Alert>
          )}
          {!running && engineer?.status === 'succeeded' && engineer.summary && (
            <Alert severity="success" icon={false}>{engineer.summary}{engineer.model_id ? ` · Model ${engineer.model_id}` : ''}</Alert>
          )}
          <RequestedChanges req={props.req} can={props.can} />
          <Screen items={items} reports={reports} conf={conf.data ?? undefined}
            questions={!running && (state.data?.runs ?? []).some((r) => r.agent_key === 'requirement_engineer' && r.status === 'succeeded') ? questions.data ?? undefined : undefined} refresh={() => setTick((t) => t + 1)}
            checking={busy.some((r) => r.agent_key === 'quality_checker')} {...props} />
        </Stack>
      )}
    </Loadable>
  );
}
