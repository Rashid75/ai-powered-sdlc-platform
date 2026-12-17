import Button from '@mui/material/Button';
import Card from '@mui/material/Card';
import CardActions from '@mui/material/CardActions';
import CardContent from '@mui/material/CardContent';
import Grid from '@mui/material/Grid';
import Rating from '@mui/material/Rating';
import Stack from '@mui/material/Stack';
import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableHead from '@mui/material/TableHead';
import TableRow from '@mui/material/TableRow';
import Typography from '@mui/material/Typography';
import { useEffect, useRef, useState } from 'react';

import { endpoints } from '../../../shared/api/endpoints';
import { useApi } from '../../../shared/api/useApi';
import { ActionError, Empty, Loadable, Section, StatusChip } from '../../../shared/ui/common';
import { humanize } from '../../../shared/ui/format';
import { useAction } from '../../../shared/ui/useAction';
import type { TabProps } from '../shared';

export function AgentsTab({ req, onChanged, can }: TabProps) {
  const canRun = can('requirement.analyze') && !req.is_locked;
  const canEdit = can('requirement.edit') && !req.is_locked;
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
  return (
    <Stack spacing={2}>
      <Typography variant="body2" color="text.secondary">
        Assistants read this requirement through explicit, read-only tools and return suggestions
        only. Nothing they produce is confirmed, sent or approved without a person.
      </Typography>
      <ActionError error={action.error} />
      <Loadable state={agents}>
        {(list) => (
          <Grid container spacing={2}>
            {list.map((a) => (
              <Grid key={a.key} size={{ xs: 12, md: 6 }}>
                <Card variant="outlined" sx={{ height: '100%' }}>
                  <CardContent>
                    <Typography variant="h3" component="h3">{a.name}</Typography>
                    <Typography variant="body2" sx={{ my: 1 }}>{a.description}</Typography>
                    <Typography variant="caption" color="text.secondary">Reads: {a.context_tools.map(humanize).join(', ')}</Typography>
                  </CardContent>
                  <CardActions>
                    <Button disabled={!a.is_enabled || !canRun || action.busy || busyKeys.has(a.key)}
                      onClick={() => void action.run(() => endpoints.runAgent(req.id, a.key), () => setTick((t) => t + 1))}>
                      {a.is_enabled ? 'Run' : 'Disabled by admin'}
                    </Button>
                  </CardActions>
                </Card>
              </Grid>
            ))}
          </Grid>
        )}
      </Loadable>
      <Section title="Findings (gaps, ambiguities, risks)">
        <Loadable state={findings}>
          {(list) => list.length === 0 ? <Empty>No findings yet.</Empty> : (
            <Table size="small">
              <TableHead><TableRow><TableCell>Kind</TableCell><TableCell>Finding</TableCell><TableCell>Severity</TableCell><TableCell>Status</TableCell><TableCell /></TableRow></TableHead>
              <TableBody>
                {list.map((f) => (
                  <TableRow key={f.id}>
                    <TableCell>{humanize(f.kind)}</TableCell>
                    <TableCell>{f.text}</TableCell>
                    <TableCell>{humanize(f.severity)}</TableCell>
                    <TableCell><StatusChip value={f.status} /></TableCell>
                    <TableCell>
                      {canEdit && f.status === 'open' && (
                        <Button size="small" onClick={() => void action.run(
                          () => endpoints.updateFinding(req.id, f.id, { status: 'dismissed', resolution_note: 'Not applicable' }),
                          () => setTick((t) => t + 1))}>Dismiss</Button>
                      )}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </Loadable>
      </Section>
      <Section title="Run history">
        <Loadable state={runs}>
          {({ list }) => list.length === 0 ? <Empty>No runs yet.</Empty> : (
            <Table size="small">
              <TableHead><TableRow><TableCell>When</TableCell><TableCell>Assistant</TableCell><TableCell>Status</TableCell><TableCell>Provider</TableCell><TableCell>Result</TableCell><TableCell>Rate</TableCell></TableRow></TableHead>
              <TableBody>
                {list.map((r) => (
                  <TableRow key={r.id}>
                    <TableCell>{new Date(r.created_at).toLocaleString()}</TableCell>
                    <TableCell>{humanize(r.agent_key)}</TableCell>
                    <TableCell><StatusChip value={r.status} /></TableCell>
                    <TableCell>{r.provider_kind ? `${humanize(r.provider_kind)} ${r.model_id ?? ''}` : '–'}</TableCell>
                    <TableCell>{r.error ?? r.summary}</TableCell>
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
          )}
        </Loadable>
      </Section>
    </Stack>
  );
}
