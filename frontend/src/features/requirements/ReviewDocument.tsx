import Alert from '@mui/material/Alert';
import Button from '@mui/material/Button';
import Card from '@mui/material/Card';
import Checkbox from '@mui/material/Checkbox';
import Chip from '@mui/material/Chip';
import LinearProgress from '@mui/material/LinearProgress';
import Link from '@mui/material/Link';
import Stack from '@mui/material/Stack';
import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableContainer from '@mui/material/TableContainer';
import TableHead from '@mui/material/TableHead';
import TableRow from '@mui/material/TableRow';
import Typography from '@mui/material/Typography';
import { useState } from 'react';
import { Link as RouterLink, useLocation, useNavigate } from 'react-router';

import { endpoints } from '../../shared/api/endpoints';
import type { DocumentInfo, Statement } from '../../shared/api/types';
import { useApi } from '../../shared/api/useApi';
import { ActionError, EmptyState, Loadable, PanelHeader } from '../../shared/ui/common';
import { humanize } from '../../shared/ui/format';
import { edge, muted } from '../../shared/ui/styles';
import { useAction } from '../../shared/ui/useAction';
import { analyseAndWait, type TabProps } from './shared';
import { StageFooter } from './stages/parts';

interface Data { docs: DocumentInfo[]; pending: Record<string, Statement[]> }

/** The step between uploading a document and AI analysis: choose which of its statements count.
 * Everything starts ticked. What is left unticked stays in Source documents and is not analysed. */
export function ReviewDocument({ req, can, onChanged }: TabProps) {
  const navigate = useNavigate();
  const failedUploads = (useLocation().state as { failedUploads?: string[] } | null)?.failedUploads ?? [];
  const action = useAction();
  const [phase, setPhase] = useState<string>();
  const [unticked, setUnticked] = useState<string[]>([]);
  const state = useApi(async (): Promise<Data> => {
    const docs = await endpoints.documents(req.id);
    const lists = await Promise.all(docs.map((d) => (d.pending > 0 ? endpoints.statements(d.id) : Promise.resolve([]))));
    return {
      docs,
      pending: Object.fromEntries(docs.map((d, i) => [d.id, (lists[i] ?? []).filter((s) => s.status === 'pending')])),
    };
  }, req.id);
  const canEdit = can('requirement.edit') && !req.is_locked;
  const canAnalyse = can('requirement.analyze') && !req.is_locked;
  const toggle = (ids: string[], on: boolean) =>
    setUnticked(on ? unticked.filter((x) => !ids.includes(x)) : [...new Set([...unticked, ...ids])]);

  return (
    <Loadable state={state}>
      {({ docs, pending }) => {
        const all = Object.values(pending).flat();
        const chosen = all.filter((s) => !unticked.includes(s.id));
        const failed = docs.filter((d) => d.status === 'failed');
        const accepted = docs.reduce((n, d) => n + d.accepted, 0);
        const go = (analyse: boolean) => void action.run(async () => {
          try {
            for (const d of docs) {
              const ids = (pending[d.id] ?? []).filter((s) => chosen.includes(s)).map((s) => s.id);
              if (ids.length) await endpoints.acceptStatements(d.id, ids);
            }
          } catch (err) {
            state.reload(); // some documents may already be accepted: show what is left
            throw err;
          }
          if (analyse) {
            setPhase('Running AI analysis…');
            await analyseAndWait(req.id);
          }
          onChanged();
          void navigate(`?tab=${analyse ? 'analysis' : 'intake'}`);
        });
        const acceptLabel = chosen.length > 0 ? 'Accept and run AI analysis' : 'Run AI analysis';
        return (
          <Stack spacing={3}>
            <div>
              <Typography variant="h2">Review your document</Typography>
              <Typography sx={{ ...muted, mt: 0.5 }}>
                These are the statements found in it. Untick anything that should not count, such as background, old rules or mistakes.
              </Typography>
            </div>
            {failedUploads.map((m) => <Alert key={m} severity="error">{m}</Alert>)}
            {failedUploads.length > 0 && (
              <Typography variant="body2">
                The requirement is saved. You can upload again in <Link component={RouterLink} to="?tab=documents">Source documents</Link>.
              </Typography>
            )}
            {failed.map((d) => (
              <Alert key={d.id} severity="error" action={canEdit && (
                <Button color="inherit" size="small" disabled={action.busy}
                  onClick={() => void action.run(async () => {
                    setPhase(`Reading ${d.filename}…`);
                    await endpoints.retryDocument(d.id);
                    state.reload();
                  })}>
                  Try again
                </Button>
              )}>
                <strong>{d.filename}</strong> could not be read: {d.error ?? 'no reason given'}. The analysis will not use it.
              </Alert>
            ))}
            {docs.filter((d) => d.status === 'extracted').map((d) => {
              const rows = pending[d.id] ?? [];
              const ids = rows.map((s) => s.id);
              const on = rows.filter((s) => !unticked.includes(s.id)).length;
              return (
                <Card key={d.id} component="section" aria-label={d.filename}>
                  <PanelHeader title={d.filename} action={(
                    <>
                      {d.accepted > 0 && <Chip size="small" variant="outlined" color="success" label={`${d.accepted} already accepted`} />}
                      {rows.length > 0 && <Chip size="small" variant="outlined" label={`${on} of ${rows.length} selected`} />}
                    </>
                  )} />
                  {rows.length === 0 ? (
                    <Typography sx={{ ...muted, px: 2.5, py: 2 }}>
                      {d.accepted > 0 ? 'Nothing left to review.' : 'No requirement statements were found in this document.'}
                    </Typography>
                  ) : (
                    <TableContainer>
                      <Table size="small" aria-label={`Statements in ${d.filename}`} sx={edge}>
                        <TableHead>
                          <TableRow>
                            <TableCell padding="checkbox">
                              <Checkbox size="small" checked={on === rows.length} indeterminate={on > 0 && on < rows.length}
                                disabled={!canEdit || action.busy} onChange={(e) => toggle(ids, e.target.checked)}
                                slotProps={{ input: { 'aria-label': `Select all in ${d.filename}` } }} />
                            </TableCell>
                            <TableCell>Statement</TableCell><TableCell>Where</TableCell><TableCell>Suggested type</TableCell>
                          </TableRow>
                        </TableHead>
                        <TableBody>
                          {rows.map((s) => (
                            <TableRow key={s.id}>
                              <TableCell padding="checkbox">
                                <Checkbox size="small" checked={!unticked.includes(s.id)} disabled={!canEdit || action.busy}
                                  onChange={(e) => toggle([s.id], e.target.checked)}
                                  slotProps={{ input: { 'aria-label': `Use: ${s.text}` } }} />
                              </TableCell>
                              <TableCell sx={{ color: unticked.includes(s.id) ? 'text.disabled' : undefined }}>{s.text}</TableCell>
                              <TableCell sx={muted}>{[s.page && `p.${s.page}`, s.section].filter(Boolean).join(' · ')}</TableCell>
                              <TableCell>{humanize(s.suggested_type)}</TableCell>
                            </TableRow>
                          ))}
                        </TableBody>
                      </Table>
                    </TableContainer>
                  )}
                </Card>
              );
            })}
            {docs.length === 0 && failedUploads.length === 0 && <Card><EmptyState title="No documents on this requirement" /></Card>}
            <ActionError error={action.error} />
            {action.busy && phase && <LinearProgress aria-label={phase} />}
            <StageFooter summary={all.length > 0
              ? `${chosen.length} of ${all.length} selected. Unticked statements stay in Source documents and are not analysed.`
              : accepted > 0 ? `${accepted} accepted statements will be analysed.` : 'The analysis will use only your description.'}>
              <Button disabled={action.busy} onClick={() => void navigate('?tab=intake')}>Decide later</Button>
              {canEdit && chosen.length > 0 && !canAnalyse && (
                <Button variant="contained" disabled={action.busy} onClick={() => go(false)}>Accept statements</Button>
              )}
              {canEdit && canAnalyse && (
                <Button variant="contained" disabled={action.busy} onClick={() => go(true)}>
                  {action.busy && phase ? phase : acceptLabel}
                </Button>
              )}
            </StageFooter>
          </Stack>
        );
      }}
    </Loadable>
  );
}
