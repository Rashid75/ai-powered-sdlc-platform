import Button from '@mui/material/Button';
import Stack from '@mui/material/Stack';
import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableHead from '@mui/material/TableHead';
import TableRow from '@mui/material/TableRow';
import Typography from '@mui/material/Typography';
import { useState } from 'react';

import { endpoints } from '../../../shared/api/endpoints';
import { useApi } from '../../../shared/api/useApi';
import { ActionError, Empty, Loadable, Section, StatusChip } from '../../../shared/ui/common';
import { useAction } from '../../../shared/ui/useAction';
import type { TabProps } from '../shared';

export function TraceTab({ req, can }: TabProps) {
  const [tick, setTick] = useState(0);
  const rows = useApi(() => endpoints.traceability(req.id), `${req.id}|${tick}`);
  const jobs = useApi(() => endpoints.jiraJobs(req.id), `${req.id}|j|${tick}`);
  const action = useAction();
  return (
    <Stack spacing={2}>
      <Section title="Traceability matrix">
        <Loadable state={rows}>
          {(list) => list.length === 0 ? <Empty>No stories yet.</Empty> : (
            <Table size="small">
              <TableHead><TableRow><TableCell>Story</TableCell><TableCell>Acceptance criterion</TableCell><TableCell>Tests</TableCell><TableCell>Jira</TableCell><TableCell>Gap</TableCell></TableRow></TableHead>
              <TableBody>
                {list.map((r, i) => (
                  <TableRow key={i}>
                    <TableCell>{r.story_key} {r.story_title}</TableCell>
                    <TableCell>{r.criterion_key} {r.criterion_title}</TableCell>
                    <TableCell>{r.tests.join(', ')}</TableCell>
                    <TableCell>{r.external_issues.join(', ')}</TableCell>
                    <TableCell>{r.gap && <Typography variant="body2" color="warning.main">{r.gap}</Typography>}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </Loadable>
      </Section>
      <Section title="Jira" action={can('integration.sync') && (
        <Button variant="contained" disabled={req.status !== 'approved' || action.busy}
          onClick={() => void action.run(() => endpoints.jiraSync(req.id), () => setTick((t) => t + 1))}>
          Send approved baseline to Jira
        </Button>
      )}>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
          Only an approved, locked baseline is sent: one epic plus one story per user story with its
          acceptance criteria. Re-sending is safe; existing issues are reused and only failures are retried.
        </Typography>
        <ActionError error={action.error} />
        <Loadable state={jobs}>
          {(list) => list.length === 0 ? <Empty>Not sent yet.</Empty> : (
            <Stack spacing={1}>
              {list.map((j) => (
                <div key={j.id}>
                  <Typography component="div">v{j.version_label} · attempt {j.attempts} · {j.summary} <StatusChip value={j.status} /></Typography>
                  {j.items.map((it, n) => (
                    <Typography key={n} variant="body2" color={it.error ? 'error' : 'text.secondary'}>
                      {it.kind}: {it.title} → {it.external_key ?? it.error}
                    </Typography>
                  ))}
                </div>
              ))}
            </Stack>
          )}
        </Loadable>
      </Section>
    </Stack>
  );
}
