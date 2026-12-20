import DownloadOutlined from '@mui/icons-material/DownloadOutlined';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Card from '@mui/material/Card';
import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableContainer from '@mui/material/TableContainer';
import TableHead from '@mui/material/TableHead';
import TableRow from '@mui/material/TableRow';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import { useState } from 'react';

import { endpoints } from '../../../shared/api/endpoints';
import { useApi } from '../../../shared/api/useApi';
import { ActionError, EmptyState, Loadable, PanelHeader, StatusChip } from '../../../shared/ui/common';
import { humanize } from '../../../shared/ui/format';
import { edge, muted } from '../../../shared/ui/styles';
import { useAction } from '../../../shared/ui/useAction';
import { STAGE_LABELS, type TabProps } from '../shared';

const when = (iso: string) => new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
const stageName = (stage: string) => STAGE_LABELS[stage] ?? humanize(stage);

export function VersionsTab({ req, onChanged, can }: TabProps) {
  const versions = useApi(() => endpoints.versions(req.id), req.id);
  const history = useApi(() => endpoints.transitions(req.id), `${req.id}|t`);
  const [reason, setReason] = useState('');
  const exporting = useAction();
  const change = useAction();
  const download = () =>
    void exporting.run(async () => {
      const text = await endpoints.exportMarkdown(req.id);
      const url = URL.createObjectURL(new Blob([text], { type: 'text/markdown' }));
      const a = document.createElement('a');
      a.href = url;
      a.download = `${req.key}-v${req.current_version_label}.md`;
      a.click();
      URL.revokeObjectURL(url);
    });
  return (
    <Stack spacing={3}>
      {can('requirement.edit') && req.status === 'approved' && (
        <Card>
          <PanelHeader title="Change the approved requirement" />
          <Box sx={{ p: 2.5 }}>
            <Typography variant="body2" sx={{ ...muted, mb: 2 }}>
              This starts a new draft version. The approved version stays as it is until the new one is signed off.
            </Typography>
            <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1.5}>
              <TextField size="small" fullWidth label="Reason for change" value={reason} onChange={(e) => setReason(e.target.value)} />
              <Button variant="contained" disabled={reason.trim().length < 5 || change.busy} sx={{ whiteSpace: 'nowrap' }}
                onClick={() => void change.run(() => endpoints.startChange(req.id, reason), onChanged)}>
                Start change
              </Button>
            </Stack>
            <ActionError error={change.error} />
          </Box>
        </Card>
      )}
      <Card>
        <PanelHeader title="Versions" count={versions.data ? String(versions.data.length) : undefined}
          action={(
            <Button size="small" variant="outlined" startIcon={<DownloadOutlined />} disabled={exporting.busy} onClick={download}>
              Export Markdown
            </Button>
          )} />
        <Box sx={{ px: 2.5 }}><ActionError error={exporting.error} /></Box>
        <Loadable state={versions}>
          {(list) => (
            <TableContainer>
              <Table size="small" aria-label="Versions" sx={edge}>
                <TableHead>
                  <TableRow>
                    <TableCell>Version</TableCell><TableCell>Status</TableCell><TableCell>Reason</TableCell>
                    <TableCell>Started</TableCell><TableCell>Approved</TableCell><TableCell>Content hash</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {list.map((v) => (
                    <TableRow key={v.id}>
                      <TableCell sx={{ whiteSpace: 'nowrap' }}>
                        <strong>v{v.label}</strong>
                        {v.label === req.current_version_label && <Chip size="small" variant="outlined" label="Current" sx={{ ml: 1 }} />}
                      </TableCell>
                      <TableCell><StatusChip value={v.status} /></TableCell>
                      <TableCell sx={{ minWidth: 200 }}>{v.change_reason ?? '–'}</TableCell>
                      <TableCell sx={{ ...muted, whiteSpace: 'nowrap' }}>{when(v.created_at)}</TableCell>
                      <TableCell sx={{ ...muted, whiteSpace: 'nowrap' }}>{v.approved_at ? when(v.approved_at) : '–'}</TableCell>
                      <TableCell sx={{ ...muted, fontFamily: 'monospace', whiteSpace: 'nowrap' }} title={v.content_hash}>{v.content_hash.slice(0, 16)}…</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TableContainer>
          )}
        </Loadable>
      </Card>
      <Card>
        <PanelHeader title="Stage history" count={history.data?.length ? 'Newest first' : undefined} />
        <Loadable state={history}>
          {(list) => list.length === 0 ? <EmptyState title="No stage changes yet">Each move to another stage is recorded here.</EmptyState> : (
            <TableContainer>
              <Table size="small" aria-label="Stage history" sx={edge}>
                <TableHead>
                  <TableRow><TableCell>Stage</TableCell><TableCell>Status after</TableCell><TableCell>What happened</TableCell><TableCell>When</TableCell></TableRow>
                </TableHead>
                <TableBody>
                  {[...list].sort((a, b) => b.created_at.localeCompare(a.created_at)).map((t) => (
                    <TableRow key={t.created_at} sx={{ verticalAlign: 'top' }}>
                      <TableCell sx={{ whiteSpace: 'nowrap' }}>
                        {t.from_stage === t.to_stage ? stageName(t.to_stage) : `${stageName(t.from_stage)} → ${stageName(t.to_stage)}`}
                      </TableCell>
                      <TableCell><StatusChip value={t.to_status} /></TableCell>
                      <TableCell sx={{ minWidth: 220, whiteSpace: 'pre-line', overflowWrap: 'anywhere' }}>{t.reason ?? '–'}</TableCell>
                      <TableCell sx={{ ...muted, whiteSpace: 'nowrap' }}>{when(t.created_at)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TableContainer>
          )}
        </Loadable>
      </Card>
    </Stack>
  );
}
