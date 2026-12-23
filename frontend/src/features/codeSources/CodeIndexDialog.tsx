import SearchOutlined from '@mui/icons-material/SearchOutlined';
import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import InputAdornment from '@mui/material/InputAdornment';
import Tab from '@mui/material/Tab';
import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableHead from '@mui/material/TableHead';
import TablePagination from '@mui/material/TablePagination';
import TableRow from '@mui/material/TableRow';
import Tabs from '@mui/material/Tabs';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import { useState } from 'react';

import { endpoints } from '../../shared/api/endpoints';
import type { CodeDependency, CodeSnapshot, CodeSymbol } from '../../shared/api/types';
import { useApi } from '../../shared/api/useApi';
import { Empty, Loadable } from '../../shared/ui/common';
import { INDEX_KINDS, shortSha } from './labels';

const mono = { fontFamily: 'monospace', fontSize: 13, wordBreak: 'break-all' } as const;

type Page = { items: (CodeSymbol | CodeDependency)[]; total: number };

/** What the platform learned from the code at one commit: routes, entities, business rules,
 * classes, functions and dependencies, each with its file and line. Names and values only: the
 * code itself stays in GitHub. */
export function CodeIndexDialog({ snapshot, title, onClose }: { snapshot?: CodeSnapshot; title: string; onClose: () => void }) {
  const [kind, setKind] = useState('route');
  const [q, setQ] = useState('');
  const [page, setPage] = useState(0);
  const [size, setSize] = useState(25);
  const id = snapshot?.id;
  const rows = useApi<Page>(
    () => {
      if (!id) return Promise.resolve({ items: [], total: 0 });
      return kind === 'dependency'
        ? endpoints.snapshotDependencies(id, q.trim(), page * size, size)
        : endpoints.snapshotSymbols(id, kind, q.trim(), page * size, size);
    },
    `${id ?? ''}|${kind}|${q}|${page}|${size}`,
  );
  const close = () => { setQ(''); setPage(0); setKind('route'); onClose(); };
  const stats = snapshot?.index_stats ?? {};
  return (
    <Dialog open={Boolean(snapshot)} onClose={close} maxWidth="lg" fullWidth aria-labelledby="code-index-title">
      <DialogTitle id="code-index-title">Code index of {title} at {shortSha(snapshot?.commit_sha)}</DialogTitle>
      <DialogContent>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
          Found in the code at this commit and used by the Requirement Analyst as references. The platform keeps names,
          values of business-rule constants, and where each is (file and line), never the code.
        </Typography>
        <Tabs value={kind} onChange={(_e, v: string) => { setKind(v); setPage(0); }} variant="scrollable"
          aria-label="Kind of entry" sx={{ mb: 1.5 }}>
          {INDEX_KINDS.map((k) => (
            <Tab key={k.key} value={k.key} label={`${k.label} (${(stats[k.key] ?? 0).toLocaleString()})`} />
          ))}
        </Tabs>
        <TextField size="small" fullWidth placeholder="Search by name, path or value" value={q} sx={{ mb: 1.5 }}
          onChange={(e) => { setQ(e.target.value); setPage(0); }}
          slotProps={{
            htmlInput: { 'aria-label': 'Search the code index', maxLength: 200 },
            input: { startAdornment: <InputAdornment position="start"><SearchOutlined fontSize="small" /></InputAdornment> },
          }} />
        <Loadable state={rows}>
          {(data) => data.items.length === 0 ? <Empty>Nothing found.</Empty> : (
            <>
              {kind === 'dependency' ? (
                <Table size="small" aria-label="Dependencies">
                  <TableHead>
                    <TableRow>
                      <TableCell>Package</TableCell><TableCell>Version</TableCell>
                      <TableCell>Ecosystem</TableCell><TableCell>Declared in</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {(data.items as CodeDependency[]).map((d) => (
                      <TableRow key={`${d.manifest_path}|${d.name}`}>
                        <TableCell sx={mono}>{d.name}</TableCell>
                        <TableCell sx={mono}>{d.version ?? '—'}</TableCell>
                        <TableCell>{d.ecosystem}</TableCell>
                        <TableCell sx={mono}>{d.manifest_path}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              ) : (
                <Table size="small" aria-label="Code index entries">
                  <TableHead>
                    <TableRow>
                      <TableCell>Name</TableCell>
                      <TableCell>{kind === 'rule' ? 'Value' : 'Detail'}</TableCell>
                      <TableCell>Where</TableCell>
                      <TableCell>Language</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {(data.items as CodeSymbol[]).map((s) => (
                      <TableRow key={`${s.path}|${s.line}|${s.name}`}>
                        <TableCell sx={mono}>{s.name}</TableCell>
                        <TableCell sx={mono}>{s.detail ?? '—'}</TableCell>
                        <TableCell sx={mono}>{s.path}:{s.line}</TableCell>
                        <TableCell>{s.language}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
              <TablePagination component="div" count={data.total} page={page} rowsPerPage={size}
                rowsPerPageOptions={[25, 50, 100]} labelRowsPerPage="Per page"
                onPageChange={(_e, p) => setPage(p)}
                onRowsPerPageChange={(e) => { setSize(Number(e.target.value)); setPage(0); }} />
            </>
          )}
        </Loadable>
      </DialogContent>
      <DialogActions><Button onClick={close}>Close</Button></DialogActions>
    </Dialog>
  );
}
