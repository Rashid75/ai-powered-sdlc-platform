import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Card from '@mui/material/Card';
import List from '@mui/material/List';
import ListItem from '@mui/material/ListItem';
import Rating from '@mui/material/Rating';
import Stack from '@mui/material/Stack';
import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableContainer from '@mui/material/TableContainer';
import TableHead from '@mui/material/TableHead';
import TableRow from '@mui/material/TableRow';
import Typography from '@mui/material/Typography';
import { useEffect, useRef, useState } from 'react';

import { endpoints } from '../../../shared/api/endpoints';
import { useApi } from '../../../shared/api/useApi';
import { ActionError, EmptyState, Loadable, PanelHeader, StatusChip } from '../../../shared/ui/common';
import { timeAgo } from '../../../shared/ui/dates';
import { humanize } from '../../../shared/ui/format';
import { edge, muted } from '../../../shared/ui/styles';
import { useAction } from '../../../shared/ui/useAction';
import type { TabProps } from '../shared';

export function AgentsTab({ req, onChanged, can }: TabProps) {
  const closed = req.is_locked || req.status === 'rejected';
  const canRun = can('requirement.analyze') && !closed;
  const canEdit = can('requirement.edit') && !closed;
  const agents = useApi(endpoints.agents, 'agents');
  const [tick, setTick] = useState(0);
  const runs = useApi(
    () => endpoints.agentRuns(req.id).then((list) => ({ list, at: Date.now() })),
    `${req.id}|${tick}`,
  );
  const action = useAction();
  // Runs still open after 5 minutes are abandoned; the server closes them on the next request.
  const busyKeys = new Set(
    (runs.data?.list ?? [])
      .filter((r) => (r.status === 'queued' || r.status === 'running') && (runs.data?.at ?? 0) - Date.parse(r.created_at) < 300_000)
      .map((r) => r.agent_key),
  );
  const active = busyKeys.size > 0;

  // Poll only this tab while a run is open; refresh the workspace once, when runs finish.
  const wasActive = useRef(false);
  useEffect(() => {
    if (active) {
      wasActive.current = true;
      const timer = window.setTimeout(() => setTick((t) => t + 1), 1500);
      return () => window.clearTimeout(timer);
    }
    if (wasActive.current && runs.data) {
      wasActive.current = false;
      onChanged();
    }
    return undefined;
  }, [active, tick, onChanged, runs.data]);

  const findings = useApi(() => endpoints.findings(req.id), `${req.id}|f|${tick}`);
  const open = findings.data?.filter((f) => f.status === 'open').length ?? 0;
  const lastRun = (key: string) => (runs.data?.list ?? [])
    .filter((r) => r.agent_key === key)
    .sort((a, b) => b.created_at.localeCompare(a.created_at))[0];
  return (
    <Stack spacing={3}>
      <ActionError error={action.error} />
      <Card>
        <PanelHeader title="Assistants" />
        <Typography variant="body2" sx={{ ...muted, px: 2.5, py: 1.5, maxWidth: 860 }}>
          Assistants only read this requirement and return suggestions. Nothing they produce is confirmed, sent or approved
          without a person.
        </Typography>
        <Loadable state={agents}>
          {(list) => (
            <List disablePadding aria-label="Assistants" sx={{ borderTop: 1, borderColor: 'divider' }}>
              {list.map((a, n) => {
                const last = lastRun(a.key);
                const running = busyKeys.has(a.key);
                return (
                  <ListItem key={a.key} divider={n < list.length - 1} sx={{ px: 2.5, py: 1.75, gap: 2, flexWrap: { xs: 'wrap', sm: 'nowrap' } }}>
                    <Box sx={{ flexGrow: 1, minWidth: 0 }}>
                      <Typography sx={{ fontWeight: 600 }}>{a.name}</Typography>
                      <Typography variant="body2">{a.description}</Typography>
                      <Typography variant="body2" sx={{ ...muted, mt: 0.5 }}>
                        {running ? 'Running now' : last ? `Last run: ${timeAgo(last.created_at)} · ${humanize(last.status)}` : 'Not run yet'}
                        {' · '}Reads {a.context_tools.map((c) => c.replace(/^read_/, '').replace(/_/g, ' ')).join(', ')}
                      </Typography>
                    </Box>
                    {!a.is_enabled ? <Typography variant="body2" sx={{ ...muted, whiteSpace: 'nowrap' }}>Disabled by admin</Typography> : canRun && (
                      <Button size="small" variant="outlined" aria-label={`Run ${a.name}`} disabled={action.busy || running} sx={{ flexShrink: 0 }}
                        onClick={() => void action.run(() => endpoints.runAgent(req.id, a.key), () => setTick((t) => t + 1))}>
                        {running ? 'Running…' : last ? 'Run again' : 'Run'}
                      </Button>
                    )}
                  </ListItem>
                );
              })}
            </List>
          )}
        </Loadable>
      </Card>
      <Card>
        <PanelHeader title="Findings" count={findings.data?.length ? `${open} open of ${findings.data.length}` : undefined} />
        <Loadable state={findings}>
          {(list) => list.length === 0 ? <EmptyState title="No findings yet">Gaps, ambiguities and risks appear here after an assistant runs.</EmptyState> : (
            <TableContainer>
              <Table size="small" aria-label="Findings" sx={edge}>
                <TableHead>
                  <TableRow>
                    <TableCell>Finding</TableCell><TableCell>Kind</TableCell><TableCell>Severity</TableCell><TableCell>Status</TableCell>
                    {canEdit && <TableCell />}
                  </TableRow>
                </TableHead>
                <TableBody>
                  {[...list].sort((a, b) => Number(b.status === 'open') - Number(a.status === 'open')).map((f) => (
                    <TableRow key={f.id} sx={{ verticalAlign: 'top' }}>
                      <TableCell sx={{ minWidth: 260 }}>
                        {f.title && <Typography variant="body2" sx={{ fontWeight: 600 }}>{f.title}</Typography>}
                        <Typography variant="body2" sx={f.title ? muted : undefined}>{f.text}</Typography>
                      </TableCell>
                      <TableCell>{humanize(f.kind)}</TableCell>
                      <TableCell>{humanize(f.severity)}</TableCell>
                      <TableCell><StatusChip value={f.status} /></TableCell>
                      {canEdit && (
                        <TableCell align="right">
                          {f.status === 'open' && (
                            <Button size="small" aria-label={`Dismiss: ${f.title ?? f.text}`} disabled={action.busy} onClick={() => void action.run(
                              () => endpoints.updateFinding(req.id, f.id, { status: 'dismissed', resolution_note: 'Not applicable' }),
                              () => setTick((t) => t + 1))}>Dismiss</Button>
                          )}
                        </TableCell>
                      )}
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TableContainer>
          )}
        </Loadable>
      </Card>
      <Card>
        <PanelHeader title="Run history" count={runs.data?.list.length ? String(runs.data.list.length) : undefined} />
        <Loadable state={runs}>
          {({ list }) => list.length === 0 ? <EmptyState title="No runs yet">Run an assistant above to see its result here.</EmptyState> : (
            <TableContainer>
              <Table size="small" aria-label="Run history" sx={edge}>
                <TableHead>
                  <TableRow>
                    <TableCell>Assistant</TableCell><TableCell>Status</TableCell><TableCell>Result</TableCell>
                    <TableCell>When</TableCell><TableCell>Rate</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {list.map((r) => (
                    <TableRow key={r.id} sx={{ verticalAlign: 'top' }}>
                      <TableCell sx={{ minWidth: 160 }}>
                        <Typography variant="body2" sx={{ fontWeight: 600 }}>{humanize(r.agent_key)}</Typography>
                        {r.provider_kind && (
                          <Typography variant="body2" sx={muted}>
                            {r.provider_kind === 'local_heuristic' ? 'Local rules engine' : r.model_id ?? humanize(r.provider_kind)}
                          </Typography>
                        )}
                      </TableCell>
                      <TableCell><StatusChip value={r.status} /></TableCell>
                      <TableCell sx={{ minWidth: 260, color: r.error ? 'error.main' : undefined }}>{r.error ?? r.summary}</TableCell>
                      <TableCell sx={{ ...muted, whiteSpace: 'nowrap' }} title={new Date(r.created_at).toLocaleString()}>{timeAgo(r.created_at)}</TableCell>
                      <TableCell>
                        {r.status === 'succeeded' && (
                          <Rating size="small" aria-label="Rate this run"
                            onChange={(_, v) => { if (v) void action.run(() => endpoints.rateRun(r.id, v)); }} />
                        )}
                      </TableCell>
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
