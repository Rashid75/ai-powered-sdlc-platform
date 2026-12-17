import Button from '@mui/material/Button';
import Stack from '@mui/material/Stack';
import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableHead from '@mui/material/TableHead';
import TableRow from '@mui/material/TableRow';
import TextField from '@mui/material/TextField';
import { useState } from 'react';

import { endpoints } from '../../../shared/api/endpoints';
import { useApi } from '../../../shared/api/useApi';
import { ActionError, Loadable, Section, StatusChip } from '../../../shared/ui/common';
import { useAction } from '../../../shared/ui/useAction';
import type { TabProps } from '../shared';

export function VersionsTab({ req, onChanged, can }: TabProps) {
  const versions = useApi(() => endpoints.versions(req.id), req.id);
  const history = useApi(() => endpoints.transitions(req.id), `${req.id}|t`);
  const [reason, setReason] = useState('');
  const action = useAction();
  const download = () =>
    void action.run(async () => {
      const text = await endpoints.exportMarkdown(req.id);
      const url = URL.createObjectURL(new Blob([text], { type: 'text/markdown' }));
      const a = document.createElement('a');
      a.href = url;
      a.download = `${req.key}-v${req.current_version_label}.md`;
      a.click();
      URL.revokeObjectURL(url);
    });
  return (
    <Stack spacing={2}>
      <Section title="Versions" action={<Button variant="outlined" onClick={download}>Export Markdown</Button>}>
        <ActionError error={action.error} />
        <Loadable state={versions}>
          {(list) => (
            <Table size="small">
              <TableHead><TableRow><TableCell>Version</TableCell><TableCell>Status</TableCell><TableCell>Content hash</TableCell><TableCell>Reason</TableCell><TableCell>Approved</TableCell></TableRow></TableHead>
              <TableBody>
                {list.map((v) => (
                  <TableRow key={v.id}>
                    <TableCell>v{v.label}</TableCell>
                    <TableCell><StatusChip value={v.status} /></TableCell>
                    <TableCell sx={{ fontFamily: 'monospace' }}>{v.content_hash.slice(0, 16)}…</TableCell>
                    <TableCell>{v.change_reason}</TableCell>
                    <TableCell>{v.approved_at ? new Date(v.approved_at).toLocaleString() : ''}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </Loadable>
        {can('requirement.edit') && req.status === 'approved' && (
          <Stack direction="row" spacing={1} sx={{ mt: 2 }}>
            <TextField size="small" fullWidth label="Reason for change (starts a new draft version)" value={reason}
              onChange={(e) => setReason(e.target.value)} />
            <Button variant="outlined" disabled={reason.trim().length < 5 || action.busy}
              onClick={() => void action.run(() => endpoints.startChange(req.id, reason), onChanged)}>
              Start change
            </Button>
          </Stack>
        )}
      </Section>
      <Section title="Stage history">
        <Loadable state={history}>
          {(list) => (
            <Table size="small">
              <TableHead><TableRow><TableCell>When</TableCell><TableCell>From</TableCell><TableCell>To</TableCell><TableCell>Status</TableCell><TableCell>Reason</TableCell></TableRow></TableHead>
              <TableBody>
                {list.map((t, i) => (
                  <TableRow key={i}>
                    <TableCell>{new Date(t.created_at).toLocaleString()}</TableCell>
                    <TableCell>{t.from_stage}</TableCell>
                    <TableCell>{t.to_stage}</TableCell>
                    <TableCell><StatusChip value={t.to_status} /></TableCell>
                    <TableCell>{t.reason}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </Loadable>
      </Section>
    </Stack>
  );
}
