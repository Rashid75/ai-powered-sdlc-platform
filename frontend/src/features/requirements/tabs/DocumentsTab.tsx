import Button from '@mui/material/Button';
import Checkbox from '@mui/material/Checkbox';
import Stack from '@mui/material/Stack';
import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableHead from '@mui/material/TableHead';
import TableRow from '@mui/material/TableRow';
import Typography from '@mui/material/Typography';
import { useState } from 'react';

import { endpoints } from '../../../shared/api/endpoints';
import { useApi } from '../../../shared/api/useApi';
import { ActionError, Empty, Loadable, Section, StatusChip } from '../../../shared/ui/common';
import { humanize } from '../../../shared/ui/format';
import { useAction } from '../../../shared/ui/useAction';
import type { TabProps } from '../shared';

function Statements({ docId, onChanged }: { docId: string; onChanged: () => void }) {
  const [tick, setTick] = useState(0);
  const state = useApi(() => endpoints.statements(docId), `${docId}|${tick}`);
  const [selected, setSelected] = useState<string[]>([]);
  const action = useAction();
  const done = () => { setSelected([]); setTick((t) => t + 1); onChanged(); };
  return (
    <Loadable state={state}>
      {(rows) => (
        <>
          <Stack direction="row" spacing={1} sx={{ my: 1 }}>
            <Button size="small" variant="contained" disabled={!selected.length || action.busy}
              onClick={() => void action.run(() => endpoints.acceptStatements(docId, selected), done)}>
              Accept as draft items ({selected.length})
            </Button>
            <Button size="small" disabled={!selected.length || action.busy}
              onClick={() => void action.run(() => endpoints.rejectStatements(docId, selected), done)}>
              Reject
            </Button>
          </Stack>
          <ActionError error={action.error} />
          <Table size="small">
            <TableHead><TableRow><TableCell padding="checkbox" /><TableCell>Statement</TableCell><TableCell>Where</TableCell><TableCell>Suggested type</TableCell><TableCell>Status</TableCell></TableRow></TableHead>
            <TableBody>
              {rows.map((s) => (
                <TableRow key={s.id}>
                  <TableCell padding="checkbox">
                    <Checkbox size="small" disabled={s.status !== 'pending'} checked={selected.includes(s.id)}
                      slotProps={{ input: { 'aria-label': `Select statement ${s.seq}` } }}
                      onChange={(e) => setSelected(e.target.checked ? [...selected, s.id] : selected.filter((x) => x !== s.id))} />
                  </TableCell>
                  <TableCell>{s.text}</TableCell>
                  <TableCell>{s.page ? `p.${s.page}` : ''} {s.section}</TableCell>
                  <TableCell>{humanize(s.suggested_type)} ({Math.round(s.confidence * 100)}%)</TableCell>
                  <TableCell><StatusChip value={s.status} /></TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </>
      )}
    </Loadable>
  );
}

export function DocumentsTab({ req, onChanged, can }: TabProps) {
  const canEdit = can('requirement.edit') && !req.is_locked;
  const [tick, setTick] = useState(0);
  const docs = useApi(() => endpoints.documents(req.id), `${req.id}|${tick}`);
  const [open, setOpen] = useState<string>();
  const action = useAction();
  return (
    <Section title="Source documents" action={canEdit && (
      <Button variant="contained" component="label" disabled={action.busy}>
        Upload BRD / spec
        <input hidden type="file" accept=".pdf,.docx,.txt,.md"
          onChange={(e) => {
            const file = e.target.files?.[0];
            e.target.value = '';
            if (file) void action.run(() => endpoints.uploadDocument(req.id, file), () => setTick((t) => t + 1));
          }} />
      </Button>
    )}>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
        PDF, DOCX, TXT or MD up to 10 MB. Files are parsed, never executed; macro-enabled and
        password-protected files are refused. Extracted statements become items only when you accept them.
      </Typography>
      <ActionError error={action.error} />
      <Loadable state={docs}>
        {(list) => list.length === 0 ? <Empty>No documents yet.</Empty> : (
          <Stack spacing={2}>
            {list.map((d) => (
              <div key={d.id}>
                <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
                  <Typography sx={{ flexGrow: 1 }}>
                    <strong>{d.filename}</strong> · {(d.size_bytes / 1024).toFixed(0)} KB · {d.pending} pending, {d.accepted} accepted
                  </Typography>
                  <StatusChip value={d.status} />
                  <Button size="small" onClick={() => setOpen(open === d.id ? undefined : d.id)}>
                    {open === d.id ? 'Hide' : 'Review statements'}
                  </Button>
                </Stack>
                {d.error && <Typography color="error">{d.error}</Typography>}
                {open === d.id && <Statements docId={d.id} onChanged={onChanged} />}
              </div>
            ))}
          </Stack>
        )}
      </Loadable>
    </Section>
  );
}
