import DeleteOutlined from '@mui/icons-material/DeleteOutlined';
import DescriptionOutlined from '@mui/icons-material/DescriptionOutlined';
import FileUploadOutlined from '@mui/icons-material/FileUploadOutlined';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Card from '@mui/material/Card';
import CardContent from '@mui/material/CardContent';
import Chip from '@mui/material/Chip';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import Divider from '@mui/material/Divider';
import IconButton from '@mui/material/IconButton';
import Stack from '@mui/material/Stack';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import { useState } from 'react';

import { endpoints } from '../../shared/api/endpoints';
import type { DocumentInfo } from '../../shared/api/types';
import { useApi } from '../../shared/api/useApi';
import { ActionError, Empty, Loadable, StatusChip } from '../../shared/ui/common';
import { useAction } from '../../shared/ui/useAction';
import { Statements } from '../requirements/tabs/DocumentsTab';
import { UploadDocumentsDialog } from './UploadDocumentsDialog';

function DeleteDocument({ doc, onDeleted }: { doc: DocumentInfo; onDeleted: () => void }) {
  const [open, setOpen] = useState(false);
  const action = useAction();
  return (
    <>
      <Tooltip title="Delete">
        <IconButton size="small" aria-label={`Delete ${doc.filename}`} onClick={() => setOpen(true)}>
          <DeleteOutlined fontSize="small" />
        </IconButton>
      </Tooltip>
      <Dialog open={open} onClose={() => setOpen(false)} aria-labelledby="delete-doc-title">
        <DialogTitle id="delete-doc-title">Delete {doc.filename}?</DialogTitle>
        <DialogContent>
          <Typography>
            The file and its statements are removed, and the AI analysis stops using them. Findings that already
            cite it keep their text. The deletion is recorded in the audit trail.
          </Typography>
          <ActionError error={action.error} />
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setOpen(false)}>Cancel</Button>
          <Button color="error" variant="contained" disabled={action.busy}
            onClick={() => void action.run(() => endpoints.deleteDocument(doc.id), () => { setOpen(false); onDeleted(); })}>
            Delete
          </Button>
        </DialogActions>
      </Dialog>
    </>
  );
}

/** Project page section: documentation of how the system works today. People upload it here and
 * accept the statements that are true; only accepted statements are used by the AI analysis. */
export function CurrentSystem({ projectId, canEdit, canManage }: { projectId: string; canEdit: boolean; canManage: boolean }) {
  const [tick, setTick] = useState(0);
  const docs = useApi(() => endpoints.projectDocuments(projectId), `${projectId}|${tick}`);
  const [reviewing, setReviewing] = useState<DocumentInfo>();
  const action = useAction();
  const refresh = () => setTick((t) => t + 1);
  const [uploading, setUploading] = useState(false);
  const list = docs.data ?? [];
  const accepted = list.reduce((n, d) => n + d.accepted, 0);
  return (
    <Card component="section" aria-label="Current system">
      <CardContent>
        <Stack direction={{ xs: 'column', sm: 'row' }} sx={{ gap: 1.5, alignItems: { sm: 'center' }, mb: 0.5 }}>
          <Box sx={{ flexGrow: 1 }}>
            <Typography variant="h3" component="h2">Current system</Typography>
            <Typography variant="body2" color="text.secondary">
              Policies, process guides and system specs that describe how things work today. The AI analysis checks
              every requirement in this project against the statements you accept.
            </Typography>
          </Box>
          <Chip size="small" variant="outlined" sx={{ flexShrink: 0 }} label={`${list.length} document${list.length === 1 ? '' : 's'} · ${accepted} accepted statement${accepted === 1 ? '' : 's'}`} />
          {canEdit && (
            <Button variant="contained" startIcon={<FileUploadOutlined />} onClick={() => setUploading(true)}
              sx={{ whiteSpace: 'nowrap', flexShrink: 0 }}>
              Add documents
            </Button>
          )}
        </Stack>
        <ActionError error={action.error} />
        <Box sx={{ mt: 2 }}>
          <Loadable state={docs}>
            {(rows) => rows.length === 0 ? <Empty>No current-system documents yet.</Empty> : (
              <Stack divider={<Divider flexItem />} sx={{ border: 1, borderColor: 'divider', borderRadius: 3 }}>
                {rows.map((d) => (
                  <Stack key={d.id} direction="row" spacing={1.5} sx={{ px: 2, py: 1.25, alignItems: 'center' }}>
                    <DescriptionOutlined fontSize="small" sx={{ color: 'text.secondary' }} />
                    <Box sx={{ flexGrow: 1, minWidth: 0 }}>
                      <Typography sx={{ fontWeight: 600 }} noWrap>{d.filename}</Typography>
                      <Typography variant="body2" color="text.secondary">
                        {d.pending} pending · {d.accepted} accepted · {d.rejected ?? 0} rejected · added {new Date(d.created_at).toLocaleDateString()}
                      </Typography>
                      {d.error && <Typography color="error" variant="body2">{d.error}</Typography>}
                    </Box>
                    <StatusChip value={d.status} />
                    {d.status === 'failed' ? canEdit && (
                      <Button size="small" disabled={action.busy}
                        onClick={() => void action.run(() => endpoints.retryDocument(d.id), refresh)}>
                        Try again
                      </Button>
                    ) : (
                      <Button size="small" onClick={() => setReviewing(d)}>
                        {canEdit && d.pending > 0 ? 'Review statements' : 'View statements'}
                      </Button>
                    )}
                    {canManage && <DeleteDocument doc={d} onDeleted={refresh} />}
                  </Stack>
                ))}
              </Stack>
            )}
          </Loadable>
        </Box>
      </CardContent>
      <UploadDocumentsDialog
        open={uploading}
        onClose={() => setUploading(false)}
        title="Add current-system documents"
        description="Policies, process guides and system specs that describe how things work today. Each file is read into statements you review; only accepted statements are used by the AI analysis."
        upload={(file, onProgress) => endpoints.uploadProjectDocument(projectId, file, onProgress)}
        onUploaded={refresh}
      />
      <Dialog open={Boolean(reviewing)} onClose={() => setReviewing(undefined)} maxWidth="lg" fullWidth
        aria-labelledby="review-doc-title">
        <DialogTitle id="review-doc-title">{reviewing?.filename}</DialogTitle>
        <DialogContent>
          <Typography variant="body2" color="text.secondary">
            Accept the statements that are true of the system today. Only accepted statements are used by the AI
            analysis; nothing becomes part of a requirement.
          </Typography>
          {reviewing && (
            <Statements docId={reviewing.id} onChanged={refresh} acceptLabel="Accept as current system" canEdit={canEdit} />
          )}
        </DialogContent>
        <DialogActions><Button onClick={() => setReviewing(undefined)}>Close</Button></DialogActions>
      </Dialog>
    </Card>
  );
}
