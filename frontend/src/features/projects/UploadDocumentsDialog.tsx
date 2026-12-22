import CheckCircleOutlined from '@mui/icons-material/CheckCircleOutlined';
import CloseOutlined from '@mui/icons-material/CloseOutlined';
import CloudUploadOutlined from '@mui/icons-material/CloudUploadOutlined';
import ErrorOutlineOutlined from '@mui/icons-material/ErrorOutlineOutlined';
import InsertDriveFileOutlined from '@mui/icons-material/InsertDriveFileOutlined';
import LockOutlined from '@mui/icons-material/LockOutlined';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import IconButton from '@mui/material/IconButton';
import LinearProgress from '@mui/material/LinearProgress';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import { useRef, useState } from 'react';

import type { DocumentInfo } from '../../shared/api/types';

/** File types the server accepts; it checks the content again, this is only to fail fast. */
const TYPES: Record<string, { label: string; color: string }> = {
  pdf: { label: 'PDF', color: '#D92D20' },
  docx: { label: 'DOCX', color: '#1570EF' },
  xlsx: { label: 'XLSX', color: '#079455' },
  txt: { label: 'TXT', color: '#475467' },
  md: { label: 'MD', color: '#475467' },
};
const MAX_BYTES = 10 * 1024 * 1024;
const MAX_FILES = 10;

type Status = 'ready' | 'invalid' | 'uploading' | 'done' | 'failed';
interface Entry {
  id: string;
  file: File;
  status: Status;
  progress: number;
  message?: string;
  result?: DocumentInfo;
}

const extension = (name: string) => name.split('.').pop()?.toLowerCase() ?? '';

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function check(file: File, queued: Entry[]): string | undefined {
  if (!TYPES[extension(file.name)]) return 'This file type is not accepted.';
  if (file.size === 0) return 'The file is empty.';
  if (file.size > MAX_BYTES) return `Larger than ${formatSize(MAX_BYTES)}.`;
  if (queued.some((e) => e.file.name === file.name && e.file.size === file.size)) return 'Already in the list.';
  return undefined;
}

function TypeBadge({ name }: { name: string }) {
  const type = TYPES[extension(name)];
  return (
    <Box sx={{ position: 'relative', width: 36, height: 40, flexShrink: 0, color: 'text.secondary' }}>
      <InsertDriveFileOutlined sx={{ fontSize: 40 }} />
      {type && (
        <Box component="span" sx={{
          position: 'absolute', left: -4, bottom: 6, px: 0.5, borderRadius: 0.75, fontSize: 9, fontWeight: 700,
          lineHeight: '14px', color: '#fff', bgcolor: type.color,
        }}>
          {type.label}
        </Box>
      )}
    </Box>
  );
}

function Row({ entry, onRemove, busy }: { entry: Entry; onRemove: () => void; busy: boolean }) {
  const { file, status } = entry;
  const failed = status === 'invalid' || status === 'failed';
  return (
    <Stack direction="row" spacing={1.5} sx={{
      p: 1.5, alignItems: 'center', borderRadius: 2.5, border: 1,
      borderColor: failed ? 'error.light' : 'divider', bgcolor: failed ? '#FEF3F2' : 'background.paper',
    }}>
      <TypeBadge name={file.name} />
      <Box sx={{ flexGrow: 1, minWidth: 0 }}>
        <Stack direction="row" spacing={1} sx={{ alignItems: 'baseline' }}>
          <Typography sx={{ fontWeight: 600 }} noWrap title={file.name}>{file.name}</Typography>
          <Typography variant="caption" color="text.secondary" sx={{ flexShrink: 0 }}>{formatSize(file.size)}</Typography>
        </Stack>
        {status === 'uploading' && (
          <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mt: 0.5 }}>
            <LinearProgress variant={entry.progress < 100 ? 'determinate' : 'indeterminate'} value={entry.progress}
              sx={{ flexGrow: 1, height: 6, borderRadius: 3 }} aria-label={`Uploading ${file.name}`} />
            <Typography variant="caption" color="text.secondary" sx={{ minWidth: 64, textAlign: 'right' }}>
              {entry.progress < 100 ? `${entry.progress}%` : 'Reading…'}
            </Typography>
          </Stack>
        )}
        {status === 'ready' && <Typography variant="caption" color="text.secondary">Ready to upload</Typography>}
        {status === 'done' && (
          <Typography variant="caption" color="success.dark">
            Uploaded · {entry.result?.pending ?? 0} statement{entry.result?.pending === 1 ? '' : 's'} to review
          </Typography>
        )}
        {failed && <Typography variant="caption" color="error.dark">{entry.message}</Typography>}
      </Box>
      {status === 'done' && <CheckCircleOutlined color="success" aria-label="Uploaded" />}
      {failed && <ErrorOutlineOutlined color="error" aria-label="Not uploaded" />}
      {(status === 'ready' || failed) && (
        <IconButton size="small" aria-label={`Remove ${file.name}`} onClick={onRemove} disabled={busy}>
          <CloseOutlined fontSize="small" />
        </IconButton>
      )}
    </Stack>
  );
}

/** Upload several documents at once: drag and drop or browse, check type and size before
 * sending, then upload one at a time with progress. Each file succeeds or fails on its own. */
export function UploadDocumentsDialog({ open, onClose, title, description, upload, onUploaded }: {
  open: boolean;
  onClose: () => void;
  title: string;
  description: string;
  upload: (file: File, onProgress: (percent: number) => void) => Promise<DocumentInfo>;
  onUploaded: () => void;
}) {
  const [entries, setEntries] = useState<Entry[]>([]);
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const counter = useRef(0);

  const patch = (id: string, change: Partial<Entry>) =>
    setEntries((list) => list.map((e) => (e.id === id ? { ...e, ...change } : e)));

  const add = (files: FileList | File[] | null) => {
    if (!files) return;
    setEntries((list) => {
      const next = [...list.filter((e) => e.status !== 'done')];
      for (const file of Array.from(files)) {
        if (next.length >= MAX_FILES) break;
        const message = check(file, next);
        counter.current += 1;
        next.push({ id: `f${counter.current}`, file, status: message ? 'invalid' : 'ready', progress: 0, message });
      }
      return next;
    });
  };

  const ready = entries.filter((e) => e.status === 'ready' || e.status === 'failed');
  const done = entries.filter((e) => e.status === 'done').length;
  const finished = entries.length > 0 && !busy && ready.length === 0 && done > 0;

  const start = async () => {
    setBusy(true);
    let uploaded = 0;
    for (const entry of ready) {
      patch(entry.id, { status: 'uploading', progress: 0, message: undefined });
      try {
        const result = await upload(entry.file, (progress) => patch(entry.id, { progress }));
        patch(entry.id, { status: 'done', progress: 100, result });
        uploaded += 1;
      } catch (error) {
        // A refusal (duplicate, wrong content, too large) will not change on retry; a network or
        // server error may, so only that one is offered again.
        const status = (error as { status?: number }).status ?? 0;
        patch(entry.id, {
          status: status >= 400 && status < 500 ? 'invalid' : 'failed',
          message: error instanceof Error ? error.message : 'Upload failed.',
        });
      }
    }
    setBusy(false);
    if (uploaded) onUploaded();
  };

  const close = () => {
    if (busy) return;
    setEntries([]);
    onClose();
  };

  return (
    <Dialog open={open} onClose={close} maxWidth="sm" fullWidth aria-labelledby="upload-docs-title">
      <DialogTitle id="upload-docs-title" sx={{ pb: 0.5 }}>{title}</DialogTitle>
      <DialogContent>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>{description}</Typography>
        <Box
          role="button"
          tabIndex={0}
          aria-label="Drop files here or browse"
          onClick={() => !busy && input.current?.click()}
          onKeyDown={(e) => { if ((e.key === 'Enter' || e.key === ' ') && !busy) { e.preventDefault(); input.current?.click(); } }}
          onDragOver={(e) => { e.preventDefault(); if (!busy) setDragging(true); }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => { e.preventDefault(); setDragging(false); if (!busy) add(e.dataTransfer.files); }}
          sx={{
            textAlign: 'center', px: 3, py: 4, borderRadius: 3, cursor: busy ? 'not-allowed' : 'pointer',
            border: '2px dashed', borderColor: dragging ? 'primary.main' : 'divider',
            bgcolor: dragging ? 'primary.light' : '#FCFCFD', transition: 'all .15s',
            '&:hover, &:focus-visible': busy ? undefined : { borderColor: 'primary.main', outline: 'none' },
          }}
        >
          <Box sx={{ width: 48, height: 48, mx: 'auto', mb: 1.5, display: 'grid', placeItems: 'center', borderRadius: '50%', bgcolor: 'primary.light', color: 'primary.main' }}>
            <CloudUploadOutlined />
          </Box>
          <Typography sx={{ fontWeight: 600 }}>
            {dragging ? 'Drop to add' : <>Drag and drop files, or <Box component="span" sx={{ color: 'primary.main' }}>browse</Box></>}
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
            PDF, DOCX, XLSX, TXT or MD · up to {formatSize(MAX_BYTES)} each · {MAX_FILES} files at a time
          </Typography>
          <input ref={input} hidden multiple type="file" accept={Object.keys(TYPES).map((t) => `.${t}`).join(',')}
            aria-label="Choose files to upload"
            onChange={(e) => { add(e.target.files); e.target.value = ''; }} />
        </Box>

        {entries.length > 0 && (
          <Stack spacing={1} sx={{ mt: 2 }} aria-label="Files to upload" role="list">
            {entries.map((entry) => (
              <Box role="listitem" key={entry.id}>
                <Row entry={entry} busy={busy} onRemove={() => setEntries((list) => list.filter((e) => e.id !== entry.id))} />
              </Box>
            ))}
          </Stack>
        )}

        {finished && (
          <Alert severity="success" sx={{ mt: 2 }}>
            {done} document{done === 1 ? '' : 's'} uploaded. Review the extracted statements: only the ones you accept are used.
          </Alert>
        )}

        <Stack direction="row" spacing={1} sx={{ mt: 2, alignItems: 'flex-start', color: 'text.secondary' }}>
          <LockOutlined sx={{ fontSize: 16, mt: '2px' }} />
          <Typography variant="caption">
            Files are parsed, never executed. Macro-enabled, linked and password-protected files are refused. Upload
            synthetic or approved internal documents only; every upload is recorded in the audit trail.
          </Typography>
        </Stack>
      </DialogContent>
      <DialogActions sx={{ px: 3, pb: 2.5 }}>
        {finished ? (
          <Button variant="contained" onClick={close}>Done</Button>
        ) : (
          <>
            <Button onClick={close} disabled={busy}>Cancel</Button>
            <Button variant="contained" disabled={busy || ready.length === 0} onClick={() => void start()}>
              {busy ? 'Uploading…' : ready.length ? `Upload ${ready.length} file${ready.length === 1 ? '' : 's'}` : 'Upload files'}
            </Button>
          </>
        )}
      </DialogActions>
    </Dialog>
  );
}
