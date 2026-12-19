import Alert from '@mui/material/Alert';
import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import FormControlLabel from '@mui/material/FormControlLabel';
import MenuItem from '@mui/material/MenuItem';
import Stack from '@mui/material/Stack';
import Switch from '@mui/material/Switch';
import TextField from '@mui/material/TextField';
import { useState } from 'react';
import { endpoints } from '../../../shared/api/endpoints';
import type { Item } from '../../../shared/api/types';
import { ActionError } from '../../../shared/ui/common';
import { humanize } from '../../../shared/ui/format';
import { useAction } from '../../../shared/ui/useAction';

type Field = { key: string; label: string; options?: string[]; flag?: boolean; optional?: boolean };

const DETAIL: Field[] = [{ key: 'detail', label: 'Detail' }];
/** The body fields of each item type, as the API validates them. */
const FIELDS: Record<string, Field[]> = {
  user_story: [{ key: 'as_a', label: 'As a' }, { key: 'i_want', label: 'I want' }, { key: 'so_that', label: 'So that' }],
  acceptance_criterion: [{ key: 'given', label: 'Given' }, { key: 'when', label: 'When' }, { key: 'then', label: 'Then' }],
  nfr: [
    { key: 'category', label: 'Category', options: ['security', 'performance', 'availability', 'usability', 'compliance', 'audit', 'scalability', 'maintainability', 'data'] },
    { key: 'target', label: 'Measurable target' },
    { key: 'owner_role', label: 'Owner role', optional: true },
  ],
  constraint: [
    { key: 'category', label: 'Category', options: ['regulatory', 'technical', 'data', 'business'] },
    { key: 'detail', label: 'Detail', optional: true },
  ],
  edge_case: [
    { key: 'scenario', label: 'Scenario' },
    { key: 'expected_behaviour', label: 'Expected behaviour', optional: true },
    { key: 'applies', label: 'Applies to this release', flag: true },
  ],
  business_rule: DETAIL,
  assumption: DETAIL,
  functional_requirement: DETAIL,
};

const text = (v: unknown) => (typeof v === 'string' ? v : '');

/** Edit an item's title and text. A confirmed item goes back to draft and must be confirmed again. */
export function EditItem({ item, reqId, onDone, size = 'small', label = 'Edit', variant = 'text' }: {
  item: Item; reqId: string; onDone: () => void; size?: 'small' | 'medium'; label?: string; variant?: 'text' | 'outlined';
}) {
  const fields = FIELDS[item.item_type] ?? DETAIL;
  const start = () => ({
    title: item.title,
    body: Object.fromEntries(fields.map((f) => [f.key, f.flag ? Boolean(item.body[f.key]) : text(item.body[f.key])])) as Record<string, string | boolean>,
  });
  const [open, setOpen] = useState(false);
  const [f, setF] = useState(start);
  const action = useAction();
  const confirmed = ['stakeholder_confirmed', 'approved'].includes(item.confirmation_state);
  const missing = !f.title.trim() || fields.some((x) => !x.flag && !x.optional && !String(f.body[x.key]).trim());
  const save = () => {
    // Leave optional fields out when empty, so the API's checks see "not given".
    const body = Object.fromEntries(Object.entries(f.body)
      .map(([k, v]) => [k, typeof v === 'string' ? v.trim() : v] as const)
      .filter(([, v]) => v !== ''));
    void action.run(() => endpoints.updateItem(reqId, item.id, { title: f.title.trim(), body }), () => { setOpen(false); onDone(); });
  };
  return (
    <>
      <Button size={size} variant={variant} aria-label={`Edit ${item.key}`} onClick={() => { setF(start()); setOpen(true); }}>{label}</Button>
      <Dialog open={open} onClose={() => setOpen(false)} fullWidth maxWidth="sm">
        <DialogTitle>Edit {item.key}</DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ mt: 1 }}>
            {confirmed && (
              <Alert severity="info">Saving changes puts {item.key} back to draft; someone with confirm rights confirms it again.</Alert>
            )}
            <TextField label="Title" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} />
            {fields.map((x) => x.flag ? (
              <FormControlLabel key={x.key} label={x.label} control={
                <Switch checked={Boolean(f.body[x.key])} onChange={(e) => setF({ ...f, body: { ...f.body, [x.key]: e.target.checked } })} />
              } />
            ) : (
              <TextField key={x.key} label={x.optional ? `${x.label} (optional)` : x.label} select={Boolean(x.options)}
                multiline={!x.options} minRows={x.options ? undefined : 2} value={f.body[x.key]}
                onChange={(e) => setF({ ...f, body: { ...f.body, [x.key]: e.target.value } })}>
                {x.options?.map((o) => <MenuItem key={o} value={o}>{humanize(o)}</MenuItem>)}
              </TextField>
            ))}
            <ActionError error={action.error} />
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setOpen(false)}>Cancel</Button>
          <Button variant="contained" disabled={missing || action.busy} onClick={save}>Save</Button>
        </DialogActions>
      </Dialog>
    </>
  );
}
