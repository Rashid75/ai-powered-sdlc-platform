import GitHub from '@mui/icons-material/GitHub';
import HistoryOutlined from '@mui/icons-material/HistoryOutlined';
import LinkOffOutlined from '@mui/icons-material/LinkOffOutlined';
import AccountTreeOutlined from '@mui/icons-material/AccountTreeOutlined';
import RefreshOutlined from '@mui/icons-material/RefreshOutlined';
import SyncOutlined from '@mui/icons-material/SyncOutlined';
import SearchOutlined from '@mui/icons-material/SearchOutlined';
import ShieldOutlined from '@mui/icons-material/ShieldOutlined';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Card from '@mui/material/Card';
import CardContent from '@mui/material/CardContent';
import Chip from '@mui/material/Chip';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import InputAdornment from '@mui/material/InputAdornment';
import Stack from '@mui/material/Stack';
import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableHead from '@mui/material/TableHead';
import TablePagination from '@mui/material/TablePagination';
import TableRow from '@mui/material/TableRow';
import TextField from '@mui/material/TextField';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import { type ReactNode, useEffect, useState } from 'react';

import { endpoints } from '../../shared/api/endpoints';
import type { CodeRepository, CodeSnapshot } from '../../shared/api/types';
import { useApi } from '../../shared/api/useApi';
import { ActionError, Empty, Loadable } from '../../shared/ui/common';
import { useAction } from '../../shared/ui/useAction';
import { CodeHandlingInfo } from './CodeHandlingInfo';
import { CodeIndexDialog } from './CodeIndexDialog';
import { ConnectRepositoryDialog } from './ConnectRepositoryDialog';
import { REDACTION_KINDS, SKIP_REASONS, formatSize, indexSummary, shortSha, summarise, total } from './labels';

const when = (iso: string | null | undefined) => (iso ? new Date(iso).toLocaleString() : '—');

const STATUS_CHIP: Record<string, { label: string; color: 'success' | 'warning' | 'error' | 'default' | 'info' }> = {
  completed: { label: 'Analysed', color: 'success' },
  running: { label: 'Analysing', color: 'info' },
  queued: { label: 'Queued', color: 'info' },
  failed: { label: 'Analysis failed', color: 'error' },
  cancelled: { label: 'Cancelled', color: 'default' },
};

function FilesDialog({ snapshot, title, onClose }: { snapshot?: CodeSnapshot; title: string; onClose: () => void }) {
  const [q, setQ] = useState('');
  const [page, setPage] = useState(0);
  const [size, setSize] = useState(25);
  const id = snapshot?.id;
  const files = useApi(
    () => (id ? endpoints.snapshotFiles(id, q.trim(), page * size, size) : Promise.resolve({ items: [], total: 0 })),
    `${id ?? ''}|${q}|${page}|${size}`,
  );
  const close = () => { setQ(''); setPage(0); onClose(); };
  return (
    <Dialog open={Boolean(snapshot)} onClose={close} maxWidth="md" fullWidth aria-labelledby="code-files-title">
      <DialogTitle id="code-files-title">Files of {title} at {shortSha(snapshot?.commit_sha)}</DialogTitle>
      <DialogContent>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
          What was analysed at this commit. The platform keeps only paths and sizes; the code stays in GitHub.
        </Typography>
        {snapshot?.details_purged_at && (
          <Alert severity="info" sx={{ mb: 1.5 }}>
            The file details of this older analysis were removed under the retention policy; its record is kept.
          </Alert>
        )}
        <TextField size="small" fullWidth placeholder="Search by path" value={q} sx={{ mb: 1.5 }}
          onChange={(e) => { setQ(e.target.value); setPage(0); }}
          slotProps={{
            htmlInput: { 'aria-label': 'Search files', maxLength: 200 },
            input: { startAdornment: <InputAdornment position="start"><SearchOutlined fontSize="small" /></InputAdornment> },
          }} />
        <Loadable state={files}>
          {(data) => data.items.length === 0 ? <Empty>No files match.</Empty> : (
            <>
              <Table size="small" aria-label="Analysed files">
                <TableHead>
                  <TableRow>
                    <TableCell sx={{ width: 56 }}>#</TableCell>
                    <TableCell>Path</TableCell>
                    <TableCell>Language</TableCell>
                    <TableCell align="right">Size</TableCell>
                    <TableCell align="right">Redacted</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {data.items.map((f, i) => (
                    <TableRow key={f.id}>
                      <TableCell>{page * size + i + 1}</TableCell>
                      <TableCell sx={{ fontFamily: 'monospace', fontSize: 13, wordBreak: 'break-all' }}>{f.path}</TableCell>
                      <TableCell>{f.language}</TableCell>
                      <TableCell align="right">{formatSize(f.size_bytes)}</TableCell>
                      <TableCell align="right">{f.redactions > 0 ? <Chip size="small" color="warning" label={f.redactions} /> : '—'}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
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

function HistoryDialog({ repo, onClose, onFiles }: {
  repo?: CodeRepository; onClose: () => void; onFiles: (s: CodeSnapshot) => void;
}) {
  const id = repo?.id;
  const history = useApi(() => (id ? endpoints.repositorySnapshots(id) : Promise.resolve([])), id ?? '');
  return (
    <Dialog open={Boolean(repo)} onClose={onClose} maxWidth="md" fullWidth aria-labelledby="repo-history-title">
      <DialogTitle id="repo-history-title">Analysis history of {repo?.full_name}</DialogTitle>
      <DialogContent>
        <Loadable state={history}>
          {(rows) => rows.length === 0 ? <Empty>No analyses yet.</Empty> : (
            <Table size="small" aria-label="Analysis history">
              <TableHead>
                <TableRow>
                  <TableCell>Commit</TableCell>
                  <TableCell>Branch</TableCell>
                  <TableCell>Status</TableCell>
                  <TableCell>How</TableCell>
                  <TableCell align="right">Files</TableCell>
                  <TableCell>Finished</TableCell>
                  <TableCell>By</TableCell>
                  <TableCell />
                </TableRow>
              </TableHead>
              <TableBody>
                {rows.map((s) => (
                  <TableRow key={s.id}>
                    <TableCell sx={{ fontFamily: 'monospace' }}>{shortSha(s.commit_sha)}</TableCell>
                    <TableCell>{s.ref}</TableCell>
                    <TableCell>
                      {s.status === 'completed' && s.superseded_at
                        ? <Chip size="small" variant="outlined" label="Superseded" />
                        : <Chip size="small" color={STATUS_CHIP[s.status]?.color ?? 'default'} label={STATUS_CHIP[s.status]?.label ?? s.status} />}
                    </TableCell>
                    <TableCell>
                      {s.status !== 'completed' ? '—' : s.mode === 'incremental'
                        ? `Changes only: ${s.changed_files.toLocaleString()} read, ${s.reused_files.toLocaleString()} unchanged${s.deleted_files ? `, ${s.deleted_files.toLocaleString()} removed` : ''}`
                        : 'Full'}
                    </TableCell>
                    <TableCell align="right">{s.file_count.toLocaleString()}</TableCell>
                    <TableCell>{when(s.finished_at)}</TableCell>
                    <TableCell>{s.created_by_name ?? '—'}</TableCell>
                    <TableCell>
                      {s.status === 'completed' && (s.details_purged_at
                        ? <Typography variant="caption" color="text.secondary">Details removed</Typography>
                        : <Button size="small" onClick={() => onFiles(s)}>Files</Button>)}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </Loadable>
      </DialogContent>
      <DialogActions><Button onClick={onClose}>Close</Button></DialogActions>
    </Dialog>
  );
}

function DisconnectDialog({ repo, onClose, onDone }: { repo?: CodeRepository; onClose: () => void; onDone: () => void }) {
  const [reason, setReason] = useState('');
  const action = useAction();
  const close = () => { setReason(''); action.clear(); onClose(); };
  return (
    <Dialog open={Boolean(repo)} onClose={close} aria-labelledby="disconnect-repo-title" maxWidth="sm" fullWidth>
      <DialogTitle id="disconnect-repo-title">Disconnect {repo?.full_name}?</DialogTitle>
      <DialogContent>
        <Typography sx={{ mb: 2 }}>
          The platform stops reading this repository and the AI analysis stops using it. Its analysis history (commits,
          file paths, dates) is kept for traceability. You can connect it again later. The disconnection is recorded in
          the audit trail.
        </Typography>
        <TextField label="Reason" fullWidth required multiline minRows={2} value={reason}
          onChange={(e) => setReason(e.target.value)} helperText="At least 10 characters."
          slotProps={{ htmlInput: { maxLength: 500 } }} />
        <ActionError error={action.error} />
      </DialogContent>
      <DialogActions>
        <Button onClick={close}>Cancel</Button>
        <Button color="error" variant="contained" disabled={!repo || action.busy || reason.trim().length < 10}
          onClick={() => repo && void action.run(() => endpoints.disconnectRepository(repo.id, reason.trim()), () => { close(); onDone(); })}>
          Disconnect
        </Button>
      </DialogActions>
    </Dialog>
  );
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <Box sx={{ minWidth: 140 }}>
      <Typography variant="caption" color="text.secondary" component="div">{label}</Typography>
      <Typography variant="body2" component="div" sx={{ fontWeight: 500 }}>{children}</Typography>
    </Box>
  );
}

function RepositoryCard({ repo, canManage, onFiles, onIndex, onHistory, onDisconnect, onChanged }: {
  repo: CodeRepository;
  canManage: boolean;
  onFiles: (s: CodeSnapshot) => void;
  onIndex: (s: CodeSnapshot) => void;
  onHistory: () => void;
  onDisconnect: () => void;
  onChanged: () => void;
}) {
  const action = useAction();
  const check = useAction();
  const current = repo.current_snapshot;
  const latest = repo.latest_snapshot;
  const connected = repo.status === 'connected';
  const active = repo.status !== 'disconnected';
  const redacted = current ? total(current.redactions) : 0;
  const skipped = current ? total(current.skipped) : 0;
  const status = latest ? STATUS_CHIP[latest.status] : undefined;
  const working = latest?.status === 'queued' || latest?.status === 'running';
  return (
    <Box sx={{ border: 1, borderColor: 'divider', borderRadius: 3, p: 2, opacity: connected ? 1 : 0.75 }}>
      <Stack direction="row" sx={{ alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
        <GitHub fontSize="small" sx={{ color: 'text.secondary' }} />
        <Typography sx={{ fontWeight: 600 }}>{repo.full_name}</Typography>
        <Chip size="small" variant="outlined" label={repo.visibility === 'private' ? 'Private' : 'Public'} />
        <Chip size="small" variant="outlined"
          label={repo.auth_method === 'app' ? 'GitHub App' : 'Old access token (removed)'} />
        {connected
          ? status && <Chip size="small" color={status.color} label={status.label} />
          : <Chip size="small" variant="outlined" color={repo.status === 'access_revoked' ? 'error' : 'default'}
            label={repo.status === 'access_revoked' ? 'Access revoked' : 'Disconnected'} />}
        {redacted > 0 && (
          <Tooltip title={`Removed before analysis: ${Object.entries(current?.redactions ?? {}).map(([k, n]) => `${n} ${REDACTION_KINDS[k] ?? k}`).join(', ')}. These secrets are in the repository: check whether they need rotating.`}>
            <Chip size="small" color="warning" icon={<ShieldOutlined />} label={`${redacted} secrets found`} />
          </Tooltip>
        )}
        <Box sx={{ flexGrow: 1 }} />
        {connected && canManage && (
          <Button size="small" startIcon={<SyncOutlined />} disabled={check.busy || working}
            onClick={() => void check.run(() => endpoints.checkRepository(repo.id)).then(onChanged)}>
            {check.busy ? 'Checking…' : 'Check for updates'}
          </Button>
        )}
        {active && canManage && (
          // Refresh either way: a failed analysis and lost access are recorded on the server.
          <Button size="small" startIcon={<RefreshOutlined />} disabled={action.busy || working}
            onClick={() => void action.run(() => endpoints.analyseRepository(repo.id)).then(onChanged)}>
            {working ? 'Analysing…' : connected ? 'Analyse latest commit' : 'Check access again'}
          </Button>
        )}
        <Button size="small" startIcon={<HistoryOutlined />} onClick={onHistory}>History</Button>
        {active && canManage && (
          <Button size="small" color="error" startIcon={<LinkOffOutlined />} onClick={onDisconnect}
            aria-label={`Disconnect ${repo.full_name}`}>
            Disconnect
          </Button>
        )}
      </Stack>
      <Stack direction="row" sx={{ gap: 3, flexWrap: 'wrap', mt: 1.5 }}>
        <Fact label="Owner">{repo.owner}</Fact>
        <Fact label="Branch">{repo.tracked_branch}</Fact>
        <Fact label="Current commit"><Box component="span" sx={{ fontFamily: 'monospace' }}>{shortSha(repo.latest_commit_sha)}</Box></Fact>
        <Fact label="Last analysed commit"><Box component="span" sx={{ fontFamily: 'monospace' }}>{shortSha(current?.commit_sha)}</Box></Fact>
        <Fact label="Last analysis">{when(current?.finished_at)}</Fact>
        <Fact label="Analysed files">
          {current ? (
            <Button size="small" sx={{ p: 0, minWidth: 0 }} onClick={() => onFiles(current)}
              aria-label={`View analysed files of ${repo.full_name}`}>
              {current.file_count.toLocaleString()} · {formatSize(current.total_bytes)}
            </Button>
          ) : '—'}
        </Fact>
        <Fact label="Languages">{current ? summarise(current.languages, 3) || '—' : '—'}</Fact>
        <Fact label="Code index">
          {current ? (
            <Button size="small" sx={{ p: 0, minWidth: 0, textAlign: 'left' }} startIcon={<AccountTreeOutlined fontSize="small" />}
              onClick={() => onIndex(current)} aria-label={`View the code index of ${repo.full_name}`}>
              {indexSummary(current.index_stats) || 'View'}
            </Button>
          ) : '—'}
        </Fact>
      </Stack>
      {working && (
        <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }} role="status">
          Analysing commit {shortSha(latest?.commit_sha)} in the background. This page updates when it finishes.
        </Typography>
      )}
      {repo.stale && connected && !working && (
        <Alert severity="warning" sx={{ mt: 1.5 }}>
          New commits on {repo.tracked_branch} since the last analysis (now at {shortSha(repo.latest_commit_sha)},
          analysed {shortSha(current?.commit_sha)}). The Requirement Analyst still uses the analysed commit until you analyse
          the latest one.
        </Alert>
      )}
      {skipped > 0 && current && (
        <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 1 }}>
          Left out: {Object.entries(current.skipped).map(([k, n]) => `${SKIP_REASONS[k] ?? k} ${n}`).join(' · ')}
        </Typography>
      )}
      {repo.status === 'access_revoked' && (
        <Typography variant="body2" color="error" sx={{ mt: 1 }}>
          The platform can no longer read this repository on GitHub (the App was removed from it, the repository was
          deleted or replaced, or permissions changed). Earlier analyses are kept.
        </Typography>
      )}
      {latest?.status === 'failed' && latest.error && (
        <Typography variant="body2" color="error" sx={{ mt: 1 }}>{latest.error}</Typography>
      )}
      <ActionError error={action.error ?? check.error} />
    </Box>
  );
}

/** Project page section: the existing system's GitHub repositories. GitHub is the only source of
 * code and stays the source of truth: the platform keeps what it learned (paths, languages and the
 * code index), never the code. Project managers connect, re-analyse and disconnect. */
export function SourceCode({ projectId, canManage }: { projectId: string; canManage: boolean }) {
  const [tick, setTick] = useState(0);
  const repos = useApi(() => endpoints.repositories(projectId), `${projectId}|${tick}`);
  const [connecting, setConnecting] = useState(false);
  const [files, setFiles] = useState<{ snapshot: CodeSnapshot; title: string }>();
  const [index, setIndex] = useState<{ snapshot: CodeSnapshot; title: string }>();
  const [history, setHistory] = useState<CodeRepository>();
  const [disconnecting, setDisconnecting] = useState<CodeRepository>();
  const refresh = () => setTick((t) => t + 1);
  const connected = (repos.data ?? []).filter((r) => r.status === 'connected').length;
  // Analyses run in the background: look again every few seconds while one is queued or running.
  const working = (repos.data ?? []).some((r) => r.latest_snapshot?.status === 'queued' || r.latest_snapshot?.status === 'running');
  useEffect(() => {
    if (!working) return undefined;
    const timer = window.setTimeout(() => setTick((t) => t + 1), 3000);
    return () => window.clearTimeout(timer);
  }, [working, tick]);
  return (
    <Card component="section" aria-label="Source code">
      <CardContent>
        <Stack direction="row" sx={{ gap: 1.5, alignItems: 'center', flexWrap: 'wrap' }}>
          <Stack direction="row" sx={{ alignItems: 'center', gap: 0.5 }}>
            <Typography variant="h3" component="h2">Source code</Typography>
            <CodeHandlingInfo />
          </Stack>
          <Chip size="small" variant="outlined" label={`${connected} connected repositor${connected === 1 ? 'y' : 'ies'}`} />
          <Box sx={{ flexGrow: 1 }} />
          {canManage && (
            <Button variant="contained" startIcon={<GitHub />} onClick={() => setConnecting(true)} sx={{ whiteSpace: 'nowrap' }}>
              Connect GitHub repository
            </Button>
          )}
        </Stack>
        <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5, maxWidth: 760 }}>
          The existing system's code, read from GitHub when it is analysed. The platform keeps file paths, languages,
          commit references and a code index (routes, entities, business rules and where they are), never the code
          itself; secrets found in files are removed before analysis. The Requirement Analyst cites the index.
        </Typography>
        <Stack spacing={1.5} sx={{ mt: 2 }}>
          <Loadable state={repos}>
            {(rows) => rows.length === 0 ? (
              <Empty>No repository connected yet.</Empty>
            ) : (
              <>
                {rows.map((r) => (
                  <RepositoryCard key={r.id} repo={r} canManage={canManage} onChanged={refresh}
                    onFiles={(s) => setFiles({ snapshot: s, title: r.full_name })}
                    onIndex={(s) => setIndex({ snapshot: s, title: r.full_name })}
                    onHistory={() => setHistory(r)} onDisconnect={() => setDisconnecting(r)} />
                ))}
              </>
            )}
          </Loadable>
        </Stack>
      </CardContent>
      <ConnectRepositoryDialog open={connecting} projectId={projectId} onClose={() => setConnecting(false)} onConnected={refresh} />
      <FilesDialog snapshot={files?.snapshot} title={files?.title ?? ''} onClose={() => setFiles(undefined)} />
      <CodeIndexDialog snapshot={index?.snapshot} title={index?.title ?? ''} onClose={() => setIndex(undefined)} />
      <HistoryDialog repo={history} onClose={() => setHistory(undefined)}
        onFiles={(s) => { const title = history?.full_name ?? ''; setHistory(undefined); setFiles({ snapshot: s, title }); }} />
      <DisconnectDialog repo={disconnecting} onClose={() => setDisconnecting(undefined)} onDone={refresh} />
    </Card>
  );
}
