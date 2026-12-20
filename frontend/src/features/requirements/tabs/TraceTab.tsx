import Card from '@mui/material/Card';
import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableContainer from '@mui/material/TableContainer';
import TableHead from '@mui/material/TableHead';
import TableRow from '@mui/material/TableRow';
import Typography from '@mui/material/Typography';

import { endpoints } from '../../../shared/api/endpoints';
import type { TraceRow } from '../../../shared/api/types';
import { useApi } from '../../../shared/api/useApi';
import { EmptyState, Loadable, PanelHeader } from '../../../shared/ui/common';
import { edge, muted } from '../../../shared/ui/styles';
import type { TabProps } from '../shared';

/** Story → acceptance criterion → test. Tests belong to a later phase: until the first one is linked,
 * a criterion without a test is expected and is not shown as a gap. */
export function TraceTab({ req }: TabProps) {
  const rows = useApi(() => endpoints.traceability(req.id), req.id);
  const list = rows.data ?? [];
  const testing = list.some((r) => r.tests.length > 0);
  const gapOf = (r: TraceRow) => (testing || !r.criterion_key ? r.gap : null);
  const gaps = list.filter(gapOf).length;
  return (
    <Card>
      <PanelHeader title="Traceability matrix" action={list.length > 0 && (
        <Stack direction="row" sx={{ gap: 1, py: 1, flexWrap: 'wrap', justifyContent: 'flex-end' }}>
          {!testing && <Chip size="small" variant="outlined" label="Tests come in a later phase" />}
          <Chip size="small" variant="outlined" color={gaps ? 'warning' : 'success'} label={gaps ? `${gaps} ${gaps === 1 ? 'gap' : 'gaps'}` : 'No gaps'} />
        </Stack>
      )} />
      <Typography variant="body2" sx={{ ...muted, px: 2.5, py: 1.5 }}>
        Each user story, how you will know it works, and the tests that prove it.
      </Typography>
      <Loadable state={rows}>
        {() => list.length === 0 ? <EmptyState title="No stories yet">User stories appear here once they are generated or added.</EmptyState> : (
          <TableContainer>
            <Table size="small" aria-label="Traceability matrix" sx={edge}>
              <TableHead>
                <TableRow>
                  <TableCell>User story</TableCell><TableCell>Acceptance criterion</TableCell>
                  {testing && <TableCell>Tests</TableCell>}
                </TableRow>
              </TableHead>
              <TableBody>
                {list.map((r, i) => {
                  // A story with several criteria is named once, beside the first of them.
                  const first = !r.story_key || list[i - 1]?.story_key !== r.story_key;
                  const last = !r.story_key || list[i + 1]?.story_key !== r.story_key;
                  const gap = gapOf(r);
                  const warning = <Typography variant="body2" sx={{ color: 'warning.main', fontWeight: 600 }}>{gap}</Typography>;
                  return (
                    <TableRow key={i} sx={{ verticalAlign: 'top' }}>
                      <TableCell sx={{ width: '42%', minWidth: 200, borderBottomColor: last ? undefined : 'transparent' }}>
                        {first && (
                          <>
                            <Typography variant="body2" sx={{ fontWeight: 600 }}>{r.story_title}</Typography>
                            <Typography variant="body2" sx={muted}>{r.story_key}</Typography>
                          </>
                        )}
                      </TableCell>
                      <TableCell sx={{ minWidth: 200 }}>
                        {r.criterion_key ? (
                          <>
                            <Typography variant="body2">{r.criterion_title}</Typography>
                            <Typography variant="body2" sx={muted}>{r.criterion_key}</Typography>
                          </>
                        ) : gap && warning}
                      </TableCell>
                      {testing && <TableCell>{r.tests.length > 0 ? r.tests.join(', ') : r.criterion_key && gap && warning}</TableCell>}
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          </TableContainer>
        )}
      </Loadable>
    </Card>
  );
}
