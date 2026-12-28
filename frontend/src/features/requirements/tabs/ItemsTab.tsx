import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Card from '@mui/material/Card';
import Checkbox from '@mui/material/Checkbox';
import Chip from '@mui/material/Chip';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import MenuItem from '@mui/material/MenuItem';
import Stack from '@mui/material/Stack';
import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableContainer from '@mui/material/TableContainer';
import TableHead from '@mui/material/TableHead';
import TableRow from '@mui/material/TableRow';
import TextField from '@mui/material/TextField';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import { useState } from 'react';

import { endpoints } from '../../../shared/api/endpoints';
import type { Item } from '../../../shared/api/types';
import { useApi } from '../../../shared/api/useApi';
import { ActionError, EmptyState, Loadable, PanelHeader, StatusChip } from '../../../shared/ui/common';
import { humanize } from '../../../shared/ui/format';
import { edge, muted } from '../../../shared/ui/styles';
import { useAction } from '../../../shared/ui/useAction';
import { useSession } from '../../session/useSession';
import type { TabProps } from '../shared';
import { EditItem } from '../stages/EditItem';

function describe(item: Item): string {
  const b = item.body as Record<string, string | undefined>;
  switch (item.item_type) {
    case 'user_story':
      return `As a ${b.as_a ?? ''}, I want ${b.i_want ?? ''}, so that ${b.so_that ?? ''}.`;
    case 'acceptance_criterion':
      return `Given ${b.given ?? ''}, when ${b.when ?? ''}, then ${b.then ?? ''}.`;
    case 'nfr':
      return `${humanize(b.category ?? '')}: ${b.target ?? ''}`;
    default:
      return b.detail ?? b.scenario ?? '';
  }
}

const NFR_CATEGORIES = ['security', 'performance', 'availability', 'usability', 'compliance', 'audit', 'scalability', 'maintainability', 'data'];
const TYPES = ['business_rule', 'user_story', 'acceptance_criterion', 'nfr', 'constraint', 'edge_case', 'assumption', 'functional_requirement'];

function AddItem({ reqId, stories, onClose, onDone }: { reqId: string; stories: Item[]; onClose: () => void; onDone: () => void }) {
  const [type, setType] = useState('business_rule');
  const [title, setTitle] = useState('');
  const [f, setF] = useState<Record<string, string>>({});
  const action = useAction();
  const field = (k: string, label: string) => (
    <TextField key={k} fullWidth multiline label={label} value={f[k] ?? ''} onChange={(e) => setF({ ...f, [k]: e.target.value })} />
  );
  const select = (k: string, label: string, options: string[]) => (
    <TextField key={k} select fullWidth label={label} value={f[k] ?? ''} onChange={(e) => setF({ ...f, [k]: e.target.value })}>
      {options.map((o) => <MenuItem key={o} value={o}>{humanize(o)}</MenuItem>)}
    </TextField>
  );
  const body: Record<string, string> = Object.fromEntries(Object.entries(f).filter(([, v]) => v.trim() !== ''));
  delete body.parent_id;
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="sm" aria-labelledby="add-item">
      <DialogTitle id="add-item">Add an item</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ pt: 1 }}>
          <TextField select fullWidth label="Type" value={type} onChange={(e) => { setType(e.target.value); setF({}); }}>
            {TYPES.map((t) => <MenuItem key={t} value={t}>{t === 'nfr' ? 'Non-functional requirement' : humanize(t)}</MenuItem>)}
          </TextField>
          <TextField fullWidth label="Title" value={title} onChange={(e) => setTitle(e.target.value)} />
          {type === 'user_story' && [field('as_a', 'As a'), field('i_want', 'I want'), field('so_that', 'So that')]}
          {type === 'acceptance_criterion' && [
            <TextField key="parent_id" select fullWidth label="Story" value={f.parent_id ?? ''}
              onChange={(e) => setF({ ...f, parent_id: e.target.value })}>
              {stories.map((s) => <MenuItem key={s.id} value={s.id}>{s.key} · {s.title}</MenuItem>)}
            </TextField>,
            field('given', 'Given'), field('when', 'When'), field('then', 'Then'),
          ]}
          {type === 'nfr' && [select('category', 'Category', NFR_CATEGORIES), field('target', 'Measurable target, e.g. p95 < 2 s')]}
          {type === 'constraint' && [select('category', 'Category', ['regulatory', 'technical', 'data', 'business']), field('detail', 'Detail')]}
          {type === 'edge_case' && [field('scenario', 'Scenario'), field('expected_behaviour', 'Expected behaviour')]}
          {type === 'functional_requirement' && stories.length > 0 && (
            <TextField select fullWidth label="For story (optional)" value={f.parent_id ?? ''}
              onChange={(e) => setF({ ...f, parent_id: e.target.value })}>
              <MenuItem value="">No story</MenuItem>
              {stories.map((s) => <MenuItem key={s.id} value={s.id}>{s.key} · {s.title}</MenuItem>)}
            </TextField>
          )}
          {['business_rule', 'assumption', 'functional_requirement'].includes(type) && field('detail', 'Detail')}
        </Stack>
        <ActionError error={action.error} />
      </DialogContent>
      <DialogActions>
        <Button color="inherit" onClick={onClose}>Cancel</Button>
        <Button variant="contained" disabled={title.trim().length < 3 || action.busy}
          onClick={() => void action.run(() => endpoints.createItem(reqId, {
            item_type: type, title, body, parent_id: f.parent_id || null,
          }), onDone)}>
          Add item
        </Button>
      </DialogActions>
    </Dialog>
  );
}

/** Rejecting keeps the item, with the reason, but it can no longer be edited or confirmed. */
function RejectDialog({ reqId, items, onClose, onDone }: { reqId: string; items: Item[]; onClose: () => void; onDone: () => void }) {
  const [reason, setReason] = useState('');
  const action = useAction();
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="sm" aria-labelledby="reject-items">
      <DialogTitle id="reject-items">Reject {items.length === 1 ? items[0]?.key : `${items.length} items`}?</DialogTitle>
      <DialogContent>
        <Typography variant="body2" sx={{ fontWeight: 600 }}>
          {items.length === 1 ? items[0]?.title : items.map((i) => i.key).join(', ')}
        </Typography>
        <Typography variant="body2" sx={{ ...muted, mt: 0.5, mb: 2 }}>
          A rejected item stays listed with your reason, but leaves the specification and cannot be edited or confirmed again.
        </Typography>
        <TextField autoFocus fullWidth multiline minRows={2} label="Reason" value={reason} onChange={(e) => setReason(e.target.value)}
          slotProps={{ htmlInput: { maxLength: 2000 } }} />
        <ActionError error={action.error} />
      </DialogContent>
      <DialogActions>
        <Button color="inherit" onClick={onClose}>Cancel</Button>
        <Button variant="contained" color="error" disabled={reason.trim().length < 3 || action.busy}
          onClick={() => void action.run(() => endpoints.rejectItems(reqId, items.map((i) => i.id), reason.trim()), onDone)}>
          Reject
        </Button>
      </DialogActions>
    </Dialog>
  );
}

/** The order people read a specification in. Criteria sit under their story. */
const GROUPS: [string, string][] = [
  ['user_story', 'User stories'], ['acceptance_criterion', 'Acceptance criteria'], ['functional_requirement', 'Functional requirements'],
  ['business_rule', 'Business rules'], ['nfr', 'Non-functional requirements'], ['constraint', 'Constraints'],
  ['edge_case', 'Edge cases'], ['assumption', 'Assumptions'],
];

type Filter = 'all' | 'waiting' | 'agreed' | 'rejected';
const FILTERS: Record<Filter, { label: string; match: (i: Item) => boolean }> = {
  all: { label: 'All', match: () => true },
  waiting: { label: 'Needs confirmation', match: (i) => ['draft', 'ai_suggestion'].includes(i.confirmation_state) },
  agreed: { label: 'Confirmed', match: (i) => ['stakeholder_confirmed', 'approved'].includes(i.confirmation_state) },
  rejected: { label: 'Rejected', match: (i) => i.confirmation_state === 'rejected' },
};

/** Items by type, with each criterion right after its story when both are shown. */
function grouped(list: Item[]): { title: string; rows: { item: Item; nested: boolean }[] }[] {
  const stories = new Set(list.filter((i) => i.item_type === 'user_story').map((i) => i.id));
  const isNested = (i: Item) => i.item_type === 'acceptance_criterion' && i.parent_id !== null && stories.has(i.parent_id);
  const types = [...new Set([...GROUPS.map(([k]) => k), ...list.map((i) => i.item_type)])];
  return types.map((type) => ({
    title: GROUPS.find(([k]) => k === type)?.[1] ?? humanize(type),
    rows: list.filter((i) => i.item_type === type && !isNested(i)).flatMap((i) => [
      { item: i, nested: false },
      ...list.filter((c) => isNested(c) && c.parent_id === i.id).map((c) => ({ item: c, nested: true })),
    ]),
  })).filter((g) => g.rows.length > 0);
}

export function ItemsTab({ req, onChanged, can }: TabProps) {
  const closed = req.is_locked || req.status === 'rejected';
  const canConfirm = can('requirement.confirm') && !closed;
  const canEdit = can('requirement.edit') && !closed;
  const [tick, setTick] = useState(0);
  const items = useApi(() => endpoints.items(req.id), `${req.id}|${tick}`);
  const [selected, setSelected] = useState<string[]>([]);
  const [filter, setFilter] = useState<Filter>('all');
  const [dialog, setDialog] = useState<'add' | 'reject' | null>(null);
  const action = useAction();
  const refresh = () => { setSelected([]); setDialog(null); setTick((t) => t + 1); onChanged(); };
  const myId = useSession().me?.user.id;
  // Maker-checker: whoever started the AI run cannot confirm its suggestions (the API enforces this too).
  const isMine = (i: Item) => i.origin === 'ai' && i.created_by === myId;
  const all = items.data ?? [];
  const chosen = all.filter((i) => selected.includes(i.id));
  const selectedMine = chosen.filter(isMine).map((i) => i.key);
  const columns = 4 + Number(canConfirm) + Number(canEdit);
  return (
    <Card>
      <PanelHeader title="Requirement items" count={items.data ? String(all.length) : undefined} action={(
        <Stack direction="row" sx={{ gap: 1, py: 1, flexWrap: 'wrap', justifyContent: 'flex-end' }}>
          {canEdit && <Button size="small" onClick={() => setDialog('add')}>+ Add item</Button>}
          {canConfirm && (
            <>
              <Button size="small" variant="outlined" color="error" disabled={!selected.length || action.busy} onClick={() => setDialog('reject')}>
                Reject
              </Button>
              <Button size="small" variant="contained" disabled={!selected.length || selectedMine.length > 0 || action.busy}
                onClick={() => void action.run(() => endpoints.confirmItems(req.id, selected), refresh)}>
                Confirm ({selected.length})
              </Button>
            </>
          )}
        </Stack>
      )} />
      <Typography variant="body2" sx={{ ...muted, px: 2.5, pt: 1.5, maxWidth: 900 }}>
        AI suggestions and imported text must be confirmed by a person with confirm rights before approval.
        The person who started an AI run cannot confirm its suggestions; they can still edit or reject them.
      </Typography>
      {selectedMine.length > 0 && (
        <Alert severity="warning" role="status" sx={{ mx: 2.5, mt: 1.5 }}>
          You started the AI run that suggested {selectedMine.join(', ')}. Ask another editor or a subject-matter expert to confirm.
        </Alert>
      )}
      <Box sx={{ px: 2.5 }}><ActionError error={action.error} /></Box>
      {all.length > 0 && (
        <Stack direction="row" role="group" aria-label="Filter items" sx={{ gap: 1, flexWrap: 'wrap', px: 2.5, py: 1.5 }}>
          {(Object.keys(FILTERS) as Filter[]).map((key) => (
            // Changing the filter clears the selection, so nothing out of sight is confirmed or rejected.
            <Chip key={key} label={`${FILTERS[key].label} (${all.filter(FILTERS[key].match).length})`}
              onClick={() => { setFilter(key); setSelected([]); }} aria-pressed={filter === key}
              color={filter === key ? 'primary' : 'default'} variant={filter === key ? 'filled' : 'outlined'} />
          ))}
        </Stack>
      )}
      <Loadable state={items}>
        {(list) => {
          if (list.length === 0) return <EmptyState title="No items yet">Run the Requirement Engineer or add items yourself.</EmptyState>;
          const groups = grouped(list.filter(FILTERS[filter].match));
          if (groups.length === 0) return <EmptyState title="No items match this filter" />;
          return (
            <TableContainer sx={{ borderTop: 1, borderColor: 'divider' }}>
              <Table size="small" aria-label="Requirement items" sx={edge}>
                <TableHead>
                  <TableRow>
                    {canConfirm && <TableCell padding="checkbox" />}
                    <TableCell>Key</TableCell><TableCell>Item</TableCell><TableCell>Origin</TableCell><TableCell>State</TableCell>
                    {canEdit && <TableCell />}
                  </TableRow>
                </TableHead>
                {groups.map((g) => (
                  <TableBody key={g.title}>
                    <TableRow>
                      <TableCell component="th" scope="rowgroup" colSpan={columns} sx={{ bgcolor: 'background.default', fontWeight: 600 }}>
                        {g.title}
                      </TableCell>
                    </TableRow>
                    {g.rows.map(({ item: i, nested }) => (
                      <TableRow key={i.id} sx={{ verticalAlign: 'top' }}>
                        {canConfirm && (
                          <TableCell padding="checkbox">
                            <Checkbox size="small" disabled={['approved', 'rejected'].includes(i.confirmation_state)}
                              checked={selected.includes(i.id)} slotProps={{ input: { 'aria-label': `Select ${i.key}` } }}
                              onChange={(e) => setSelected(e.target.checked ? [...selected, i.id] : selected.filter((x) => x !== i.id))} />
                          </TableCell>
                        )}
                        <TableCell sx={{ ...muted, whiteSpace: 'nowrap' }}>{i.key}</TableCell>
                        <TableCell sx={{ minWidth: 300, pl: nested ? 5 : undefined }}>
                          <Typography variant="body2" sx={{ fontWeight: 600 }}>{i.title}</Typography>
                          <Typography variant="body2" sx={muted}>{describe(i)}</Typography>
                          {i.confirmation_state === 'rejected' && i.rejected_reason && (
                            <Typography variant="body2" color="error">Rejected: {i.rejected_reason}</Typography>
                          )}
                          {i.sources.length > 0 && (
                            <Tooltip slotProps={{ tooltip: { sx: { whiteSpace: 'pre-line' } } }}
                              title={i.sources.map((s) => `${s.reference ?? s.source_type}: ${s.excerpt ?? ''}`).join('\n')}>
                              <Typography component="span" tabIndex={0} variant="body2" sx={{ color: 'primary.dark', cursor: 'help' }}>
                                {i.sources.length} {i.sources.length === 1 ? 'source' : 'sources'}
                              </Typography>
                            </Tooltip>
                          )}
                        </TableCell>
                        <TableCell sx={{ whiteSpace: 'nowrap' }}>
                          {i.origin === 'ai' ? 'AI' : humanize(i.origin)}
                          {i.confidence !== null && <Typography variant="body2" sx={muted}>{Math.round(i.confidence * 100)}% sure</Typography>}
                        </TableCell>
                        <TableCell sx={{ minWidth: 150 }}>
                          <StatusChip value={i.confirmation_state} />
                          {i.confirmed_by_name && <Typography variant="body2" sx={muted}>{i.confirmed_by_name}</Typography>}
                          {isMine(i) && i.confirmation_state === 'ai_suggestion' && (
                            <Typography variant="body2" sx={muted}>From your run: needs someone else</Typography>
                          )}
                        </TableCell>
                        {canEdit && (
                          <TableCell align="right">{i.confirmation_state !== 'rejected' && <EditItem item={i} reqId={req.id} onDone={refresh} />}</TableCell>
                        )}
                      </TableRow>
                    ))}
                  </TableBody>
                ))}
              </Table>
            </TableContainer>
          );
        }}
      </Loadable>
      {dialog === 'add' && (
        <AddItem reqId={req.id} stories={all.filter((i) => i.item_type === 'user_story' && i.confirmation_state !== 'rejected')}
          onClose={() => setDialog(null)} onDone={refresh} />
      )}
      {dialog === 'reject' && <RejectDialog reqId={req.id} items={chosen} onClose={() => setDialog(null)} onDone={refresh} />}
    </Card>
  );
}
