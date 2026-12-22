import DescriptionOutlined from '@mui/icons-material/DescriptionOutlined';
import FileUploadOutlined from '@mui/icons-material/FileUploadOutlined';
import LockOutlined from '@mui/icons-material/LockOutlined';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Chip from '@mui/material/Chip';
import Divider from '@mui/material/Divider';
import Paper from '@mui/material/Paper';
import Checkbox from '@mui/material/Checkbox';
import Stack from '@mui/material/Stack';
import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableHead from '@mui/material/TableHead';
import TableRow from '@mui/material/TableRow';
import Typography from '@mui/material/Typography';
import { useState } from 'react';
import { useSearchParams } from 'react-router';

import { endpoints } from '../../../shared/api/endpoints';
import { useApi } from '../../../shared/api/useApi';
import { ActionError, Empty, Loadable, StatusChip } from '../../../shared/ui/common';
import { humanize } from '../../../shared/ui/format';
import { useAction } from '../../../shared/ui/useAction';
import type { TabProps } from '../shared';

/** Review a document's extracted statements: select pending ones, then accept or reject them. */
export function Statements({ docId, onChanged, acceptLabel = 'Accept as draft items', canEdit = true }: {
  docId: string; onChanged: () => void; acceptLabel?: string; canEdit?: boolean;
}) {
  const [tick, setTick] = useState(0);
  const state = useApi(() => endpoints.statements(docId), `${docId}|${tick}`);
  const [selected, setSelected] = useState<string[]>([]);
  const action = useAction();
  const done = () => { setSelected([]); setTick((t) => t + 1); onChanged(); };
  return (
    <Loadable state={state}>
      {(rows) => {
        const pendingIds = rows.filter((s) => s.status === 'pending').map((s) => s.id);
        return (
        <>
          {canEdit && (
            <Stack direction="row" spacing={1} sx={{ my: 1, flexWrap: 'wrap' }}>
              <Button size="small" variant="contained" disabled={!selected.length || action.busy}
                onClick={() => void action.run(() => endpoints.acceptStatements(docId, selected), done)}>
                {acceptLabel} ({selected.length})
              </Button>
              <Button size="small" disabled={!selected.length || action.busy}
                onClick={() => void action.run(() => endpoints.rejectStatements(docId, selected), done)}>
                Reject
              </Button>
              {selected.length > 0 && (
                <Button size="small" color="inherit" disabled={action.busy} onClick={() => setSelected([])}>
                  Clear selection
                </Button>
              )}
            </Stack>
          )}
          <ActionError error={action.error} />
          <Table size="small">
            <TableHead><TableRow>
              <TableCell padding="checkbox">
                {canEdit && (
                  <Checkbox size="small" disabled={pendingIds.length === 0}
                    checked={pendingIds.length > 0 && selected.length === pendingIds.length}
                    indeterminate={selected.length > 0 && selected.length < pendingIds.length}
                    slotProps={{ input: { 'aria-label': 'Select all pending statements' } }}
                    onChange={(e) => setSelected(e.target.checked ? pendingIds : [])} />
                )}
              </TableCell>
              <TableCell>Statement</TableCell><TableCell>Where</TableCell><TableCell>Suggested type</TableCell><TableCell>Status</TableCell></TableRow></TableHead>
            <TableBody>
              {rows.map((s) => (
                <TableRow key={s.id}>
                  <TableCell padding="checkbox">
                    <Checkbox size="small" disabled={!canEdit || s.status !== 'pending'} checked={selected.includes(s.id)}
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
        );
      }}
    </Loadable>
  );
}

export function DocumentsTab({ req, onChanged, can }: TabProps) {
  const canEdit = can('requirement.edit') && !req.is_locked;
  const [, setParams] = useSearchParams();
  const [tick, setTick] = useState(0);
  const docs = useApi(() => endpoints.documents(req.id), `${req.id}|${tick}`);
  const [open, setOpen] = useState<string>();
  const [dragging, setDragging] = useState(false);
  const action = useAction();
  const upload = (file: File | undefined) => {
    if (file) void action.run(() => endpoints.uploadDocument(req.id, file), () => setTick((t) => t + 1));
  };
  const count = docs.data?.length ?? 0;
  return (
    <Paper variant="outlined" component="section" aria-label="Source documents" sx={{ p: { xs: 2.5, md: 3.5 }, borderRadius: 4 }}>
      <Stack direction="row" sx={{ alignItems: 'center', mb: 0.5 }}>
        <Typography variant="h3" component="h3" sx={{ flexGrow: 1, fontSize: 17 }}>Source documents</Typography>
        <Chip size="small" variant="outlined" label={`${count} file${count === 1 ? '' : 's'}`} />
      </Stack>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 2.5 }}>
        Extracted statements become requirement items only after you accept them.
      </Typography>
      <ActionError error={action.error} />
      {req.is_locked && (
        <Stack direction="row" spacing={2} sx={{ p: 2, mb: 2.5, borderRadius: 3, border: 1, borderColor: '#C7CBF5', bgcolor: 'primary.light' }}>
          <Box sx={{ width: 40, height: 40, flexShrink: 0, display: 'grid', placeItems: 'center', borderRadius: 2.5, border: 1, borderColor: '#C7CBF5', bgcolor: 'background.paper', color: 'primary.main' }}>
            <LockOutlined fontSize="small" />
          </Box>
          <div>
            <Typography sx={{ fontWeight: 600 }}>Baseline v{req.current_version_label} is locked</Typography>
            <Typography variant="body2" color="text.secondary">
              To add or replace documents, open a change request. The approved baseline stays unchanged until the change is approved.
            </Typography>
            <Button size="small" onClick={() => setParams({ tab: 'versions' })} sx={{ mt: 0.75, ml: -1 }}>Open change request</Button>
          </div>
        </Stack>
      )}
      {canEdit && (
        <Box component="label"
          onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => { e.preventDefault(); setDragging(false); upload(e.dataTransfer.files[0]); }}
          sx={{
            display: 'block', textAlign: 'center', p: 3.5, mb: 2.5, borderRadius: 3, cursor: action.busy ? 'wait' : 'pointer',
            border: '1px dashed', borderColor: dragging ? 'primary.main' : 'divider', bgcolor: dragging ? 'primary.light' : '#FCFCFD',
          }}>
          <input hidden type="file" accept=".pdf,.docx,.xlsx,.txt,.md" aria-label="Upload a source document" disabled={action.busy}
            onChange={(e) => { const file = e.target.files?.[0]; e.target.value = ''; upload(file); }} />
          <Box sx={{ width: 44, height: 44, mx: 'auto', mb: 1.5, display: 'grid', placeItems: 'center', borderRadius: 2.5, bgcolor: '#F2F4F7', color: 'text.secondary' }}>
            <FileUploadOutlined fontSize="small" />
          </Box>
          <Typography>
            <Box component="span" sx={{ color: 'primary.main', fontWeight: 600 }}>{action.busy ? 'Uploading…' : 'Click to upload'}</Box> or drag and drop
          </Typography>
          <Typography variant="caption" color="text.secondary">
            PDF, DOCX, XLSX, TXT or MD, up to 10 MB. Files are parsed, never executed. Macro-enabled and password-protected files are refused.
          </Typography>
        </Box>
      )}
      <Loadable state={docs}>
        {(list) => list.length === 0 ? (req.is_locked || !canEdit ? <Empty>No documents yet.</Empty> : null) : (
          <Stack divider={<Divider flexItem />} sx={{ border: 1, borderColor: 'divider', borderRadius: 3 }}>
            {list.map((d) => (
              <Box key={d.id} sx={{ px: 2, py: 1.5 }}>
                <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center' }}>
                  <DescriptionOutlined fontSize="small" sx={{ color: 'text.secondary' }} />
                  <Box sx={{ flexGrow: 1, minWidth: 0 }}>
                    <Typography sx={{ fontWeight: 600 }} noWrap>{d.filename}</Typography>
                    <Typography variant="body2" color="text.secondary">
                      {(d.size_bytes / 1024).toFixed(0)} KB · {d.pending} pending, {d.accepted} accepted
                    </Typography>
                  </Box>
                  <StatusChip value={d.status} />
                  {d.status === 'failed' ? canEdit && (
                    <Button size="small" disabled={action.busy}
                      onClick={() => void action.run(() => endpoints.retryDocument(d.id), () => setTick((t) => t + 1))}>
                      Try again
                    </Button>
                  ) : (
                    <Button size="small" onClick={() => setOpen(open === d.id ? undefined : d.id)}>
                      {open === d.id ? 'Hide' : 'Review statements'}
                    </Button>
                  )}
                </Stack>
                {d.error && <Typography color="error" variant="body2" sx={{ mt: 0.5 }}>{d.error}</Typography>}
                {open === d.id && <Box sx={{ mt: 1.5 }}><Statements docId={d.id} onChanged={onChanged} /></Box>}
              </Box>
            ))}
          </Stack>
        )}
      </Loadable>
    </Paper>
  );
}
