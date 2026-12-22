import DescriptionOutlined from '@mui/icons-material/DescriptionOutlined';
import FileUploadOutlined from '@mui/icons-material/FileUploadOutlined';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Card from '@mui/material/Card';
import Checkbox from '@mui/material/Checkbox';
import List from '@mui/material/List';
import ListItem from '@mui/material/ListItem';
import Stack from '@mui/material/Stack';
import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableContainer from '@mui/material/TableContainer';
import TableHead from '@mui/material/TableHead';
import TableRow from '@mui/material/TableRow';
import Typography from '@mui/material/Typography';
import { useState } from 'react';
import { Link as RouterLink } from 'react-router';

import { endpoints } from '../../../shared/api/endpoints';
import { useApi } from '../../../shared/api/useApi';
import { ActionError, EmptyState, Loadable, PanelHeader, StatusChip } from '../../../shared/ui/common';
import { timeAgo } from '../../../shared/ui/dates';
import { humanize } from '../../../shared/ui/format';
import { edge, muted } from '../../../shared/ui/styles';
import { useAction } from '../../../shared/ui/useAction';
import type { TabProps } from '../shared';

/** What was found in one document. Only waiting statements can be chosen. */
function Statements({ docId, filename, canEdit, onChanged }: {
  docId: string; filename: string; canEdit: boolean; onChanged: () => void;
}) {
  const state = useApi(() => endpoints.statements(docId), docId);
  const [selected, setSelected] = useState<string[]>([]);
  const action = useAction();
  const done = () => { setSelected([]); state.reload(); onChanged(); };
  return (
    <Loadable state={state}>
      {(rows) => {
        if (rows.length === 0) {
          return <Typography variant="body2" sx={{ ...muted, px: 2.5, py: 2 }}>No requirement statements were found in this document.</Typography>;
        }
        const waiting = rows.filter((s) => s.status === 'pending').map((s) => s.id);
        const choosing = canEdit && waiting.length > 0;
        return (
          <>
            {choosing && (
              <Stack direction="row" sx={{ gap: 1, px: 2.5, py: 1.5, flexWrap: 'wrap' }}>
                <Button size="small" variant="contained" disabled={!selected.length || action.busy}
                  onClick={() => void action.run(() => endpoints.acceptStatements(docId, selected), done)}>
                  Accept as draft items ({selected.length})
                </Button>
                <Button size="small" color="error" disabled={!selected.length || action.busy}
                  onClick={() => void action.run(() => endpoints.rejectStatements(docId, selected), done)}>
                  Reject
                </Button>
              </Stack>
            )}
            <ActionError error={action.error} />
            <TableContainer>
              <Table size="small" aria-label={`Statements in ${filename}`} sx={edge}>
                <TableHead>
                  <TableRow>
                    {choosing && (
                      <TableCell padding="checkbox">
                        <Checkbox size="small" checked={selected.length === waiting.length}
                          indeterminate={selected.length > 0 && selected.length < waiting.length}
                          slotProps={{ input: { 'aria-label': `Select all waiting statements in ${filename}` } }}
                          onChange={(e) => setSelected(e.target.checked ? waiting : [])} />
                      </TableCell>
                    )}
                    <TableCell>Statement</TableCell><TableCell>Where</TableCell><TableCell>Suggested type</TableCell><TableCell>Status</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {rows.map((s) => (
                    <TableRow key={s.id}>
                      {choosing && (
                        <TableCell padding="checkbox">
                          <Checkbox size="small" disabled={s.status !== 'pending'} checked={selected.includes(s.id)}
                            slotProps={{ input: { 'aria-label': `Select statement ${s.seq}` } }}
                            onChange={(e) => setSelected(e.target.checked ? [...selected, s.id] : selected.filter((x) => x !== s.id))} />
                        </TableCell>
                      )}
                      <TableCell sx={{ minWidth: 260 }}>{s.text}</TableCell>
                      <TableCell sx={muted}>{[s.page && `p.${s.page}`, s.section].filter(Boolean).join(' · ')}</TableCell>
                      <TableCell>
                        {humanize(s.suggested_type)}
                        <Typography variant="body2" sx={{ ...muted, whiteSpace: 'nowrap' }}>{Math.round(s.confidence * 100)}% sure</Typography>
                      </TableCell>
                      <TableCell><StatusChip value={s.status} /></TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TableContainer>
          </>
        );
      }}
    </Loadable>
  );
}

/** The full-page list of a requirement's documents ("More" menu). The Intake stage has its own, smaller panel. */
export function SourceDocumentsTab({ req, onChanged, can }: TabProps) {
  const canEdit = can('requirement.edit') && !req.is_locked && req.status !== 'rejected';
  const docs = useApi(() => endpoints.documents(req.id), req.id);
  const [open, setOpen] = useState<string>();
  const [dragging, setDragging] = useState(false);
  const action = useAction();
  const upload = (file: File | undefined) => {
    if (file) void action.run(() => endpoints.uploadDocument(req.id, file), docs.reload);
  };
  return (
    <Stack spacing={3}>
      {req.is_locked && (
        <Alert severity="info" action={<Button color="inherit" size="small" component={RouterLink} to="?tab=versions">Versions & changes</Button>}>
          Version {req.current_version_label} is approved and locked. To add or replace documents, start a change first.
        </Alert>
      )}
      <Card component="section" aria-label="Source documents">
        <PanelHeader title="Source documents" count={docs.data?.length ? String(docs.data.length) : undefined} />
        <Typography variant="body2" sx={{ ...muted, px: 2.5, py: 1.5 }}>
          Statements found in a document become requirement items only after you accept them.
        </Typography>
        {canEdit && (
          <Box component="label"
            onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
            onDragLeave={() => setDragging(false)}
            onDrop={(e) => { e.preventDefault(); setDragging(false); upload(e.dataTransfer.files[0]); }}
            sx={{
              display: 'flex', alignItems: 'center', gap: 2, mx: 2.5, mb: 2.5, p: 2, borderRadius: 2, cursor: action.busy ? 'wait' : 'pointer',
              border: '1.5px dashed', borderColor: dragging ? 'primary.main' : 'divider', bgcolor: dragging ? 'primary.light' : 'background.default',
            }}>
            <input hidden type="file" accept=".pdf,.docx,.xlsx,.txt,.md" aria-label="Upload a source document" disabled={action.busy}
              onChange={(e) => { const file = e.target.files?.[0]; e.target.value = ''; upload(file); }} />
            <FileUploadOutlined sx={muted} />
            <div>
              <Typography>
                <Box component="span" sx={{ color: 'primary.dark', fontWeight: 600 }}>{action.busy ? 'Uploading…' : 'Click to upload'}</Box> or drag and drop
              </Typography>
              <Typography variant="body2" sx={muted}>
                PDF, DOCX, XLSX, TXT or MD, up to 10 MB. Macro-enabled and password-protected files are refused.
              </Typography>
            </div>
          </Box>
        )}
        <Box sx={{ px: 2.5 }}><ActionError error={action.error} /></Box>
        <Loadable state={docs}>
          {(list) => list.length === 0 ? <EmptyState title="No documents yet">Files added to this requirement appear here.</EmptyState> : (
            <List disablePadding sx={{ borderTop: 1, borderColor: 'divider' }} aria-label="Documents">
              {list.map((d, i) => (
                <ListItem key={d.id} disablePadding divider={i < list.length - 1} sx={{ display: 'block' }}>
                  <Stack direction="row" sx={{ alignItems: 'center', gap: 1.5, px: 2.5, py: 1.5, flexWrap: 'wrap' }}>
                    <DescriptionOutlined fontSize="small" sx={muted} />
                    <Box sx={{ flex: '1 1 200px', minWidth: 0 }}>
                      <Typography sx={{ fontWeight: 600, overflowWrap: 'anywhere' }}>{d.filename}</Typography>
                      <Typography variant="body2" sx={muted}>
                        {Math.max(1, Math.round(d.size_bytes / 1024))} KB · Added: {timeAgo(d.created_at)} · {d.pending} waiting, {d.accepted} accepted
                      </Typography>
                      {d.error && <Typography color="error" variant="body2">{d.error}</Typography>}
                    </Box>
                    <StatusChip value={d.status} />
                    {d.status === 'failed' ? canEdit && (
                      <Button size="small" disabled={action.busy} onClick={() => void action.run(() => endpoints.retryDocument(d.id), docs.reload)}>
                        Try again
                      </Button>
                    ) : (
                      <Button size="small" aria-expanded={open === d.id} onClick={() => setOpen(open === d.id ? undefined : d.id)}>
                        {open === d.id ? 'Hide statements' : canEdit && d.pending > 0 ? 'Review statements' : 'Show statements'}
                      </Button>
                    )}
                  </Stack>
                  {open === d.id && (
                    <Box sx={{ borderTop: 1, borderColor: 'divider' }}>
                      <Statements docId={d.id} filename={d.filename} canEdit={canEdit} onChanged={() => { docs.reload(); onChanged(); }} />
                    </Box>
                  )}
                </ListItem>
              ))}
            </List>
          )}
        </Loadable>
      </Card>
    </Stack>
  );
}
