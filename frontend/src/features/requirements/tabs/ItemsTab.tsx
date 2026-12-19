import Button from '@mui/material/Button';
import Checkbox from '@mui/material/Checkbox';
import MenuItem from '@mui/material/MenuItem';
import Stack from '@mui/material/Stack';
import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableHead from '@mui/material/TableHead';
import TableRow from '@mui/material/TableRow';
import TextField from '@mui/material/TextField';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import { useState } from 'react';

import { endpoints } from '../../../shared/api/endpoints';
import type { Item } from '../../../shared/api/types';
import { useApi } from '../../../shared/api/useApi';
import { ActionError, Empty, Loadable, Section, StatusChip } from '../../../shared/ui/common';
import { humanize } from '../../../shared/ui/format';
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

function AddItem({ reqId, stories, onDone }: { reqId: string; stories: Item[]; onDone: () => void }) {
  const [type, setType] = useState('business_rule');
  const [title, setTitle] = useState('');
  const [f, setF] = useState<Record<string, string>>({});
  const action = useAction();
  const field = (k: string, label: string) => (
    <TextField key={k} size="small" label={label} value={f[k] ?? ''} onChange={(e) => setF({ ...f, [k]: e.target.value })} />
  );
  const select = (k: string, label: string, options: string[]) => (
    <TextField key={k} select size="small" label={label} value={f[k] ?? ''} sx={{ minWidth: 180 }}
      onChange={(e) => setF({ ...f, [k]: e.target.value })}>
      {options.map((o) => <MenuItem key={o} value={o}>{humanize(o)}</MenuItem>)}
    </TextField>
  );
  const body: Record<string, string> = Object.fromEntries(Object.entries(f).filter(([, v]) => v.trim() !== ''));
  delete body.parent_id;
  return (
    <Stack spacing={1} sx={{ mt: 2 }}>
      <Typography variant="h3" component="h3">Add an item</Typography>
      <Stack direction={{ xs: 'column', md: 'row' }} spacing={1}>
        <TextField select size="small" label="Type" value={type} sx={{ minWidth: 200 }} onChange={(e) => { setType(e.target.value); setF({}); }}>
          {TYPES.map((t) => <MenuItem key={t} value={t}>{humanize(t)}</MenuItem>)}
        </TextField>
        <TextField size="small" label="Title" value={title} sx={{ flexGrow: 1 }} onChange={(e) => setTitle(e.target.value)} />
      </Stack>
      <Stack direction={{ xs: 'column', md: 'row' }} spacing={1}>
        {type === 'user_story' && [field('as_a', 'As a'), field('i_want', 'I want'), field('so_that', 'So that')]}
        {type === 'acceptance_criterion' && (
          <>
            <TextField select size="small" label="Story" value={f.parent_id ?? ''} sx={{ minWidth: 160 }}
              onChange={(e) => setF({ ...f, parent_id: e.target.value })}>
              {stories.map((s) => <MenuItem key={s.id} value={s.id}>{s.key}</MenuItem>)}
            </TextField>
            {field('given', 'Given')}{field('when', 'When')}{field('then', 'Then')}
          </>
        )}
        {type === 'nfr' && (
          <>
            {select('category', 'Category', NFR_CATEGORIES)}
            {field('target', 'Measurable target, e.g. p95 < 2 s')}
          </>
        )}
        {type === 'constraint' && (
          <>
            {select('category', 'Category', ['regulatory', 'technical', 'data', 'business'])}
            {field('detail', 'Detail')}
          </>
        )}
        {type === 'edge_case' && [field('scenario', 'Scenario'), field('expected_behaviour', 'Expected behaviour')]}
        {['business_rule', 'assumption', 'functional_requirement'].includes(type) && field('detail', 'Detail')}
      </Stack>
      <div>
        <Button variant="outlined" disabled={title.trim().length < 3 || action.busy}
          onClick={() => void action.run(() => endpoints.createItem(reqId, {
            item_type: type, title, body, parent_id: f.parent_id || null,
          }), () => { setTitle(''); setF({}); onDone(); })}>
          Add
        </Button>
      </div>
      <ActionError error={action.error} />
    </Stack>
  );
}

export function ItemsTab({ req, onChanged, can }: TabProps) {
  const canConfirm = can('requirement.confirm') && !req.is_locked;
  const canEdit = can('requirement.edit') && !req.is_locked;
  const [tick, setTick] = useState(0);
  const items = useApi(() => endpoints.items(req.id), `${req.id}|${tick}`);
  const [selected, setSelected] = useState<string[]>([]);
  const action = useAction();
  const refresh = () => { setSelected([]); setTick((t) => t + 1); onChanged(); };
  const myId = useSession().me?.user.id;
  // Maker-checker: whoever started the AI run cannot confirm its suggestions (the API enforces this too).
  const isMine = (i: Item) => i.origin === 'ai' && i.created_by === myId;
  const selectedMine = items.data?.filter((i) => selected.includes(i.id) && isMine(i)).map((i) => i.key) ?? [];
  return (
    <Section title="Requirement items" action={canConfirm && (
      <>
        <Button variant="contained" disabled={!selected.length || selectedMine.length > 0 || action.busy}
          onClick={() => void action.run(() => endpoints.confirmItems(req.id, selected), refresh)}>
          Confirm ({selected.length})
        </Button>
        <Button disabled={!selected.length || action.busy}
          onClick={() => void action.run(() => endpoints.rejectItems(req.id, selected, 'Rejected in review'), refresh)}>
          Reject
        </Button>
      </>
    )}>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
        AI suggestions and imported text must be confirmed by a person with confirm rights before approval.
        The person who started an AI run cannot confirm its suggestions; they can still edit or reject them.
      </Typography>
      {selectedMine.length > 0 && (
        <Typography variant="body2" color="warning.main" sx={{ mb: 1 }} role="status">
          You started the AI run that suggested {selectedMine.join(', ')}. Ask another editor or a subject-matter expert to confirm.
        </Typography>
      )}
      <ActionError error={action.error} />
      <Loadable state={items}>
        {(list) => (
          <>
            {list.length === 0 ? <Empty>No items yet. Run the Requirement Engineer or add items.</Empty> : (
              <Table size="small">
                <TableHead><TableRow><TableCell padding="checkbox" /><TableCell>Key</TableCell><TableCell>Item</TableCell><TableCell>Origin</TableCell><TableCell>State</TableCell>{canEdit && <TableCell />}</TableRow></TableHead>
                <TableBody>
                  {list.map((i) => (
                    <TableRow key={i.id}>
                      <TableCell padding="checkbox">
                        <Checkbox size="small" disabled={!canConfirm || ['approved', 'rejected'].includes(i.confirmation_state)}
                          checked={selected.includes(i.id)} slotProps={{ input: { 'aria-label': `Select ${i.key}` } }}
                          onChange={(e) => setSelected(e.target.checked ? [...selected, i.id] : selected.filter((x) => x !== i.id))} />
                      </TableCell>
                      <TableCell>{i.key}</TableCell>
                      <TableCell>
                        <Typography variant="body2"><strong>{i.title}</strong></Typography>
                        <Typography variant="body2" color="text.secondary">{describe(i)}</Typography>
                        {i.sources.length > 0 && (
                          <Tooltip title={i.sources.map((s) => `${s.reference ?? s.source_type}: ${s.excerpt ?? ''}`).join('\n')}>
                            <Typography variant="caption" color="primary">{i.sources.length} source(s)</Typography>
                          </Tooltip>
                        )}
                      </TableCell>
                      <TableCell>{humanize(i.origin)}{i.confidence !== null ? ` · ${Math.round(i.confidence * 100)}%` : ''}</TableCell>
                      <TableCell><StatusChip value={i.confirmation_state} />{i.confirmed_by_name ? ` ${i.confirmed_by_name}` : ''}
                        {isMine(i) && i.confirmation_state === 'ai_suggestion' && (
                          <Typography variant="caption" color="text.secondary" sx={{ display: 'block' }}>From your run: needs someone else</Typography>
                        )}
                      </TableCell>
                      {canEdit && (
                        <TableCell>{i.confirmation_state !== 'rejected' && <EditItem item={i} reqId={req.id} onDone={refresh} />}</TableCell>
                      )}
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
            {canEdit && <AddItem reqId={req.id} stories={list.filter((i) => i.item_type === 'user_story')} onDone={refresh} />}
          </>
        )}
      </Loadable>
    </Section>
  );
}
