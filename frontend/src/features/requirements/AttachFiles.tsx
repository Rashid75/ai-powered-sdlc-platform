import UploadFileOutlined from '@mui/icons-material/UploadFileOutlined';
import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import { useState } from 'react';

import { muted } from '../../shared/ui/styles';

/** Matches the API's upload rules (documents module). */
const ACCEPT = '.pdf,.docx,.xlsx,.txt,.md';
const MAX_BYTES = 10 * 1024 * 1024;

const same = (a: File, b: File) => a.name === b.name && a.size === b.size;

/** Choose documents to send with a new requirement. Nothing is uploaded until it is saved. */
export function AttachFiles({ files, onChange }: { files: File[]; onChange: (files: File[]) => void }) {
  const [error, setError] = useState<string>();
  const [dragging, setDragging] = useState(false);
  const add = (list: FileList | null) => {
    const picked = Array.from(list ?? []);
    const tooBig = picked.find((f) => f.size > MAX_BYTES);
    setError(tooBig ? `${tooBig.name} is larger than 10 MB` : undefined);
    onChange([...files, ...picked.filter((f) => f.size <= MAX_BYTES && !files.some((x) => same(x, f)))]);
  };
  return (
    <div>
      <Box
        component="label"
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => { e.preventDefault(); setDragging(false); add(e.dataTransfer.files); }}
        sx={{
          display: 'flex', alignItems: 'center', gap: 2, p: 2, border: '1.5px dashed', borderRadius: 2, cursor: 'pointer',
          borderColor: dragging ? 'primary.main' : 'divider', bgcolor: dragging ? 'primary.light' : 'background.default',
        }}
      >
        <UploadFileOutlined color="action" />
        <Box sx={{ flexGrow: 1 }}>
          <Typography><strong>Have a document? Drop it here or <Box component="span" sx={{ color: 'primary.main', textDecoration: 'underline' }}>browse</Box></strong></Typography>
          <Typography variant="body2" sx={muted}>
            Optional. BRD, spec or sheet: PDF, Word, Excel, text or Markdown · up to 10 MB. You choose which of its statements to use before AI analyses them.
          </Typography>
        </Box>
        <input hidden type="file" multiple accept={ACCEPT} aria-label="Supporting files"
          onChange={(e) => { add(e.target.files); e.target.value = ''; }} />
      </Box>
      {files.length > 0 && (
        <Stack direction="row" sx={{ gap: 1, flexWrap: 'wrap', mt: 1 }}>
          {files.map((f) => (
            <Chip key={`${f.name}${f.size}`} size="small" color="success" variant="outlined" label={`${f.name} · attached`}
              onDelete={() => onChange(files.filter((x) => x !== f))} />
          ))}
        </Stack>
      )}
      {error && <Typography variant="body2" color="error" sx={{ mt: 0.5 }}>{error}</Typography>}
    </div>
  );
}
