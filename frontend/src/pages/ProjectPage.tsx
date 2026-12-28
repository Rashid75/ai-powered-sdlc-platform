import AddOutlined from '@mui/icons-material/AddOutlined';
import LockOutlined from '@mui/icons-material/LockOutlined';
import SearchOutlined from '@mui/icons-material/SearchOutlined';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Card from '@mui/material/Card';
import Chip from '@mui/material/Chip';
import InputAdornment from '@mui/material/InputAdornment';
import LinearProgress from '@mui/material/LinearProgress';
import Stack from '@mui/material/Stack';
import Tab from '@mui/material/Tab';
import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableContainer from '@mui/material/TableContainer';
import TableHead from '@mui/material/TableHead';
import TablePagination from '@mui/material/TablePagination';
import TableRow from '@mui/material/TableRow';
import Tabs from '@mui/material/Tabs';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import { useState } from 'react';
import { Link as RouterLink, useParams, useSearchParams } from 'react-router';

import { usePageCrumbs } from '../app/layout/crumbs';
import { ExportButton } from '../features/exports/ExportDialog';
import { MembersSection } from '../features/projects/MembersSection';
import { SourceCode } from '../features/codeSources/SourceCode';
import { CurrentSystem } from '../features/projects/CurrentSystem';
import { DeleteProjectButton } from '../features/projects/ProjectDeletion';
import { DeletedRequirements } from '../features/requirements/RequirementDeletion';
import { STAGE_LABELS, STAGES } from '../features/requirements/shared';
import { RequireUser } from '../features/session/RequireUser';
import { useSession } from '../features/session/useSession';
import { endpoints } from '../shared/api/endpoints';
import type { Requirement } from '../shared/api/types';
import { useApi } from '../shared/api/useApi';
import { Loadable, PanelHeader, StatusChip } from '../shared/ui/common';
import { timeAgo } from '../shared/ui/dates';
import { humanize } from '../shared/ui/format';

const muted = { color: 'text.secondary' } as const;
/** The project page's sections, as tabs so none of them sits unseen below a long list. */
const SECTIONS: [string, string][] = [
  ['requirements', 'Requirements'],
  ['current-system', 'Current system'],
  ['members', 'Members'],
];
const PAGE_SIZES = [10, 25, 50];
const STATUSES = ['draft', 'in_clarification', 'in_review', 'changes_requested', 'approved', 'rejected'];

function RequirementRow({ r, index }: { r: Requirement; index: number }) {
  const step = STAGES.indexOf(r.stage) + 1;
  return (
    <TableRow>
      <TableCell sx={{ pl: 2.5, width: 48, ...muted }}>{index}</TableCell>
      <TableCell sx={{ minWidth: 260 }}>
        <RouterLink to={`/requirements/${r.id}`}>{r.title}</RouterLink>
        <Typography variant="body2" sx={muted}>{r.key} · {humanize(r.requirement_type)}</Typography>
      </TableCell>
      <TableCell sx={{ whiteSpace: 'nowrap' }}>
        {STAGE_LABELS[r.stage] ?? humanize(r.stage)}
        {step > 0 && <Typography variant="body2" sx={muted}>Step {step} of {STAGES.length}</Typography>}
      </TableCell>
      <TableCell><StatusChip value={r.status} /></TableCell>
      <TableCell sx={{ minWidth: 140 }}>
        <Stack direction="row" sx={{ alignItems: 'center', gap: 1 }}>
          <LinearProgress variant="determinate" value={r.completeness} aria-label={`Completeness of ${r.key}`} sx={{ flexGrow: 1, height: 6, bgcolor: 'divider' }} />
          <Typography variant="body2" sx={{ ...muted, minWidth: 36, textAlign: 'right' }}>{r.completeness}%</Typography>
        </Stack>
      </TableCell>
      <TableCell sx={{ whiteSpace: 'nowrap' }}>
        <Stack direction="row" sx={{ alignItems: 'center', gap: 0.5 }}>
          v{r.current_version_label}
          {r.is_locked && <LockOutlined titleAccess="Approved and locked" sx={{ fontSize: 16, color: 'text.secondary' }} />}
        </Stack>
      </TableCell>
      <TableCell sx={{ whiteSpace: 'nowrap' }}>{r.owner_name ?? '–'}</TableCell>
      <TableCell sx={{ ...muted, whiteSpace: 'nowrap', pr: 2.5 }} title={new Date(r.updated_at).toLocaleString()}>{timeAgo(r.updated_at)}</TableCell>
    </TableRow>
  );
}

function Requirements({ projectId, canManage }: { projectId: string; canManage: boolean }) {
  const { devUser } = useSession();
  const [tick, setTick] = useState(0);
  const [search, setSearch] = useState('');
  const [status, setStatus] = useState<string | null>(null);
  const [page, setPage] = useState(0);
  const [pageSize, setPageSize] = useState(PAGE_SIZES[0] ?? 10);
  const reqs = useApi(
    () => endpoints.requirements(projectId, {
      q: search.trim() || undefined, status: status ?? undefined, limit: pageSize, offset: page * pageSize,
    }),
    `${projectId}|${search.trim()}|${status ?? ''}|${page}|${pageSize}|${devUser}|${tick}`,
  );
  // The counts follow the search but not the chosen status, so every filter shows what it would open.
  const counts = reqs.data?.status_counts ?? {};
  const all = Object.values(counts).reduce((a, b) => a + b, 0);
  const shown = STATUSES.filter((s) => counts[s] || s === status);
  const chip = (key: string | null, label: string, count: number) => (
    <Chip key={key ?? 'all'} label={`${label} (${count})`} onClick={() => { setStatus(key); setPage(0); }} aria-pressed={status === key}
      color={status === key ? 'primary' : 'default'} variant={status === key ? 'filled' : 'outlined'} />
  );
  return (
    <Card>
      <PanelHeader title="Requirements" action={<Stack direction="row" spacing={1.5} sx={{ alignItems: 'center' }}>
        {all > 0 && <ExportButton projectId={projectId} size="small" />}
        <TextField size="small" placeholder="Search by key or title" value={search} onChange={(e) => { setSearch(e.target.value); setPage(0); }}
          sx={{ width: { xs: 180, sm: 260 }, my: 1 }}
          slotProps={{
            htmlInput: { 'aria-label': 'Search requirements in this project' },
            input: { startAdornment: <InputAdornment position="start"><SearchOutlined fontSize="small" /></InputAdornment> },
          }} />
      </Stack>} />
      {(shown.length > 1 || status) && (
        <Stack direction="row" role="group" aria-label="Filter by status" sx={{ gap: 1, flexWrap: 'wrap', px: 2.5, py: 1.5, borderBottom: 1, borderColor: 'divider' }}>
          {chip(null, 'All', all)}
          {shown.map((s) => chip(s, humanize(s), counts[s] ?? 0))}
        </Stack>
      )}
      <Loadable state={reqs}>
        {(list) => list.items.length === 0 ? (
          <Box sx={{ px: 2.5, py: 5, textAlign: 'center' }}>
            <Typography variant="h3" component="p">{search.trim() || status ? 'No requirements match' : 'No requirements yet'}</Typography>
            <Typography variant="body2" sx={{ ...muted, mt: 0.5 }}>
              {search.trim() || status ? 'Try another word or status.' : 'Requirements submitted to this project appear here.'}
            </Typography>
          </Box>
        ) : (
          <>
            <TableContainer>
              <Table size="small" aria-label="Requirements">
                <TableHead>
                  <TableRow>
                    <TableCell sx={{ pl: 2.5, width: 48 }}>#</TableCell>
                    <TableCell>Requirement</TableCell>
                    <TableCell>Stage</TableCell>
                    <TableCell>Status</TableCell>
                    <TableCell>Completeness</TableCell>
                    <TableCell>Version</TableCell>
                    <TableCell>Owner</TableCell>
                    <TableCell sx={{ pr: 2.5 }}>Updated</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>{list.items.map((r, i) => <RequirementRow key={r.id} r={r} index={page * pageSize + i + 1} />)}</TableBody>
              </Table>
            </TableContainer>
            <TablePagination component="div" count={list.total} page={page} rowsPerPage={pageSize}
              rowsPerPageOptions={PAGE_SIZES} labelRowsPerPage="Per page"
              onPageChange={(_, p) => setPage(p)}
              onRowsPerPageChange={(e) => { setPageSize(Number(e.target.value)); setPage(0); }}
              sx={{ borderTop: 1, borderColor: 'divider' }} />
          </>
        )}
      </Loadable>
      {canManage && <DeletedRequirements projectId={projectId} onRestored={() => setTick((t) => t + 1)} />}
    </Card>
  );
}

function ProjectView() {
  const { projectId = '' } = useParams();
  const { devUser } = useSession();
  const project = useApi(() => endpoints.project(projectId), `${projectId}|${devUser}`);
  const perms = useApi(() => endpoints.projectPermissions(projectId), `${projectId}|${devUser}`);
  const can = (permission: string) => perms.data?.includes(permission) ?? false;
  const [params, setParams] = useSearchParams();
  const tab = SECTIONS.some(([key]) => key === params.get('tab')) ? params.get('tab') as string : 'requirements';
  // Counts on the tabs, refreshed whenever the tab changes (so an upload or new member shows).
  const totals = useApi(async () => {
    const [reqs, docs, members] = await Promise.all([
      endpoints.requirements(projectId, { limit: 1 }),
      endpoints.projectDocuments(projectId),
      endpoints.members(projectId),
    ]);
    return { requirements: reqs.total, 'current-system': docs.length, members: members.length } as Record<string, number>;
  }, `${projectId}|${devUser}|${tab}`);
  const counts = totals.data ?? {};
  usePageCrumbs(project.data ? [{ label: 'Projects & requirements', to: '/projects' }, { label: project.data.key }] : null);
  return (
    <Loadable state={project}>
      {(p) => (
        <Stack spacing={3} sx={{ maxWidth: 1280 }}>
          <Stack direction="row" sx={{ alignItems: 'flex-start', gap: 2, flexWrap: 'wrap' }}>
            <Box sx={{ flex: '1 1 320px' }}>
              <Typography variant="h1" gutterBottom>{p.name}</Typography>
              {p.description && <Typography sx={{ ...muted, maxWidth: 760 }}>{p.description}</Typography>}
              <Typography variant="body2" sx={{ ...muted, mt: 0.5 }}>
                {[p.key, `${humanize(p.data_classification)} data`, p.owner_name && `Owner: ${p.owner_name}`].filter(Boolean).join(' · ')}
              </Typography>
            </Box>
            <Stack direction="row" spacing={1.25}>
              {can('project.manage') && <DeleteProjectButton project={p} />}
              {can('requirement.create') && (
                <Button variant="contained" startIcon={<AddOutlined />} component={RouterLink} to={`/requirements/new?project=${projectId}`}>
                  New requirement
                </Button>
              )}
            </Stack>
          </Stack>
          <Box sx={{ borderBottom: 1, borderColor: 'divider' }}>
            <Tabs value={tab} onChange={(_, v: string) => setParams(v === 'requirements' ? {} : { tab: v }, { replace: true })}
              aria-label="Project sections" variant="scrollable">
              {SECTIONS.map(([key, label]) => (
                <Tab key={key} value={key} sx={{ textTransform: 'none', fontWeight: 600 }}
                  label={<Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
                    <span>{label}</span>
                    {counts[key] !== undefined && <Chip size="small" label={counts[key]} sx={{ height: 20, fontSize: 12 }} />}
                  </Stack>} />
              ))}
            </Tabs>
          </Box>
          {tab === 'requirements' && <Requirements key={projectId} projectId={projectId} canManage={can('project.manage')} />}
          {tab === 'current-system' && (
            <Stack spacing={3}>
              <CurrentSystem projectId={p.id} canEdit={can('requirement.edit')} canManage={can('project.manage')} />
              <SourceCode projectId={p.id} canManage={can('project.manage')} />
            </Stack>
          )}
          {tab === 'members' && <MembersSection projectId={p.id} canManage={can('project.manage')} />}
        </Stack>
      )}
    </Loadable>
  );
}

export function ProjectPage() {
  return <RequireUser><ProjectView /></RequireUser>;
}
