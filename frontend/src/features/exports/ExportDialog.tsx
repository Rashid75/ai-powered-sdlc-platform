import CodeOutlined from '@mui/icons-material/CodeOutlined';
import DataObjectOutlined from '@mui/icons-material/DataObjectOutlined';
import DescriptionOutlined from '@mui/icons-material/DescriptionOutlined';
import FileDownloadOutlined from '@mui/icons-material/FileDownloadOutlined';
import PictureAsPdfOutlined from '@mui/icons-material/PictureAsPdfOutlined';
import TableChartOutlined from '@mui/icons-material/TableChartOutlined';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Button, { type ButtonProps } from '@mui/material/Button';
import Checkbox from '@mui/material/Checkbox';
import CircularProgress from '@mui/material/CircularProgress';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import FormControlLabel from '@mui/material/FormControlLabel';
import ListItemIcon from '@mui/material/ListItemIcon';
import ListItemText from '@mui/material/ListItemText';
import MenuItem from '@mui/material/MenuItem';
import Radio from '@mui/material/Radio';
import RadioGroup from '@mui/material/RadioGroup';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import { useId, useState, type ReactNode } from 'react';

import { endpoints } from '../../shared/api/endpoints';
import type { ExportFormat, ExportSection, Requirement } from '../../shared/api/types';
import { useApi } from '../../shared/api/useApi';
import { ActionError, Loadable } from '../../shared/ui/common';
import { humanize } from '../../shared/ui/format';
import { useAction } from '../../shared/ui/useAction';
import { STAGE_LABELS, STAGES } from '../requirements/shared';

/** The most requirements one file may hold (also the server's limit). */
const MAX = 200;

const FORMATS: { value: ExportFormat; label: string; hint: string; icon: ReactNode }[] = [
  { value: 'docx', label: 'Word', hint: 'A document for business readers', icon: <DescriptionOutlined /> },
  { value: 'xlsx', label: 'Excel', hint: 'One sheet per topic, for QA and planning', icon: <TableChartOutlined /> },
  { value: 'pdf', label: 'PDF', hint: 'The same document, fixed, for auditors and clients', icon: <PictureAsPdfOutlined /> },
  { value: 'markdown', label: 'Markdown', hint: 'Plain text for developers and AI coding tools', icon: <CodeOutlined /> },
  { value: 'json', label: 'JSON', hint: 'Structured data for other systems', icon: <DataObjectOutlined /> },
];
const SECTIONS: [ExportSection, string][] = [
  ['answers', 'Confirmed answers'],
  ['decisions', 'Decisions'],
  ['approvals', 'Reviews and sign-offs'],
  ['quality', 'Quality and open points'],
  ['changes', 'Changes since the last approved version'],
];

function Group({ title, children }: { title: string; children: ReactNode }) {
  const id = useId();
  return (
    <Box role="group" aria-labelledby={id}>
      <Typography id={id} variant="h3" component="h3" sx={{ mb: 1 }}>{title}</Typography>
      {children}
    </Box>
  );
}

function FormatPicker({ value, onChange }: { value: ExportFormat; onChange: (f: ExportFormat) => void }) {
  const chosen = FORMATS.find((f) => f.value === value);
  return (
    <TextField select size="small" fullWidth label="Format" value={value} helperText={chosen?.hint}
      onChange={(e) => onChange(e.target.value as ExportFormat)}
      slotProps={{ select: { renderValue: () => chosen?.label } }}>
      {FORMATS.map((f) => (
        <MenuItem key={f.value} value={f.value}>
          <ListItemIcon>{f.icon}</ListItemIcon>
          <ListItemText primary={f.label} secondary={f.hint} />
        </MenuItem>
      ))}
    </TextField>
  );
}

/** Which requirements of the project go into the file: all shown are ticked until one is unticked. */
function RequirementPicker({ list, total, chosen, onChange }: {
  list: Requirement[]; total: number; chosen: Set<string>; onChange: (ids: Set<string>) => void;
}) {
  const [status, setStatus] = useState('');
  const [stage, setStage] = useState('');
  const matches = (r: Requirement, s: string, g: string) => (!s || r.status === s) && (!g || r.stage === g);
  const shown = list.filter((r) => matches(r, status, stage));
  const statuses = [...new Set(list.map((r) => r.status))];
  const stages = STAGES.filter((s) => list.some((r) => r.stage === s));
  // A filter picks what it shows, so the file never holds a ticked requirement that is out of sight.
  const filter = (s: string, g: string) => {
    setStatus(s);
    setStage(g);
    onChange(new Set(list.filter((r) => matches(r, s, g)).map((r) => r.id)));
  };
  const toggle = (id: string) => {
    const next = new Set(chosen);
    if (!next.delete(id)) next.add(id);
    onChange(next);
  };
  const all = shown.length > 0 && shown.every((r) => chosen.has(r.id));
  return (
    <Stack spacing={1.5}>
      {total > list.length && (
        <Alert severity="info">Only the newest {list.length} of {total} requirements can go into one file.</Alert>
      )}
      <Stack direction="row" spacing={1.5}>
        <TextField select size="small" fullWidth label="Status" value={status} onChange={(e) => filter(e.target.value, stage)}>
          <MenuItem value="">Any status</MenuItem>
          {statuses.map((s) => <MenuItem key={s} value={s}>{humanize(s)}</MenuItem>)}
        </TextField>
        <TextField select size="small" fullWidth label="Stage" value={stage} onChange={(e) => filter(status, e.target.value)}>
          <MenuItem value="">Any stage</MenuItem>
          {stages.map((s) => <MenuItem key={s} value={s}>{STAGE_LABELS[s]}</MenuItem>)}
        </TextField>
      </Stack>
      <Box sx={{ border: 1, borderColor: 'divider', borderRadius: 2, maxHeight: 220, overflowY: 'auto' }}>
        <FormControlLabel sx={{ display: 'flex', m: 0, px: 1, borderBottom: 1, borderColor: 'divider' }}
          control={<Checkbox size="small" checked={all} disabled={shown.length === 0}
            indeterminate={!all && chosen.size > 0} onChange={() => onChange(new Set(all ? [] : shown.map((r) => r.id)))} />}
          label={`All shown (${chosen.size} of ${shown.length} selected)`} />
        {shown.map((r) => (
          <FormControlLabel key={r.id} sx={{ display: 'flex', m: 0, px: 1 }}
            control={<Checkbox size="small" checked={chosen.has(r.id)} onChange={() => toggle(r.id)} />}
            label={<Typography variant="body2"><strong>{r.key}</strong> {r.title} · v{r.current_version_label} · {humanize(r.status)}</Typography>} />
        ))}
        {shown.length === 0 && <Typography variant="body2" color="text.secondary" sx={{ p: 2 }}>No requirements match.</Typography>}
      </Box>
    </Stack>
  );
}

function save({ blob, filename }: { blob: Blob; filename: string }) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

type Scope =
  | { req: Requirement; projectId?: undefined }
  | { req?: undefined; projectId: string };

function ExportForm({ req, projectId, onClose }: Scope & { onClose: () => void }) {
  const [format, setFormat] = useState<ExportFormat>('docx');
  const [sections, setSections] = useState<ExportSection[]>(SECTIONS.map(([key]) => key));
  const [withAi, setWithAi] = useState(false);
  const [version, setVersion] = useState('current');
  const [picked, setPicked] = useState<Set<string>>();
  const action = useAction();
  const versions = useApi(() => (req ? endpoints.versions(req.id) : Promise.resolve([])), req?.id ?? 'none');
  const reqs = useApi(
    () => (projectId ? endpoints.requirements(projectId, { limit: MAX }) : Promise.resolve(null)), projectId ?? 'none',
  );
  // "Approved baselines" lists only the requirements that have one.
  const list = (reqs.data?.items ?? []).filter((r) => version !== 'baseline' || r.baseline_version_id);
  const chosen = picked ?? new Set(list.map((r) => r.id));
  const ids = req ? [req.id] : list.filter((r) => chosen.has(r.id)).map((r) => r.id);
  const older = (versions.data ?? []).filter((v) => v.approved_at && v.label !== req?.current_version_label);
  const chooseVersion = (v: string) => { setVersion(v); setPicked(undefined); };
  const run = () => void action.run(async () => save(await endpoints.exportRequirements(req?.project_id ?? projectId ?? '', {
    format, requirement_ids: ids, version, sections, include_ai_suggestions: withAi,
  })), onClose);
  return (
    <>
      <DialogContent>
        <Stack spacing={3} sx={{ mt: 0.5 }}>
          <Group title="What to export">
            {req && (
              <TextField select size="small" fullWidth label="Version" value={version} onChange={(e) => setVersion(e.target.value)}>
                <MenuItem value="current">
                  v{req.current_version_label}, {req.is_locked ? 'approved baseline' : 'current draft'}
                </MenuItem>
                {older.map((v) => (
                  <MenuItem key={v.id} value={v.label}>v{v.label}, {v.status === 'approved' ? 'approved baseline' : 'earlier baseline'}</MenuItem>
                ))}
              </TextField>
            )}
            {projectId && (
              <>
                <RadioGroup row value={version} onChange={(e) => chooseVersion(e.target.value)} aria-label="Versions" sx={{ mb: 1 }}>
                  <FormControlLabel value="current" control={<Radio size="small" />} label="Latest version of each" />
                  <FormControlLabel value="baseline" control={<Radio size="small" />} label="Approved baselines only" />
                </RadioGroup>
                <Loadable state={reqs}>
                  {(data) => (
                    <RequirementPicker key={version} list={list} chosen={chosen} onChange={setPicked}
                      total={version === 'current' ? data?.total ?? 0 : 0} />
                  )}
                </Loadable>
              </>
            )}
          </Group>
          <FormatPicker value={format} onChange={setFormat} />
          <Group title="Include">
            <Typography variant="body2" color="text.secondary" sx={{ mb: 0.5 }}>
              The description and the specification are always included.
            </Typography>
            <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' } }}>
              {SECTIONS.map(([key, label]) => (
                <FormControlLabel key={key} label={label} control={(
                  <Checkbox size="small" checked={sections.includes(key)}
                    onChange={() => setSections((s) => (s.includes(key) ? s.filter((k) => k !== key) : [...s, key]))} />
                )} />
              ))}
            </Box>
            <FormControlLabel sx={{ mt: 1, alignItems: 'flex-start' }}
              control={<Checkbox size="small" checked={withAi} onChange={(e) => setWithAi(e.target.checked)} />}
              label={(
                <Box sx={{ pt: 0.75 }}>
                  AI suggestions nobody has confirmed
                  <Typography variant="body2" color="text.secondary">Left out unless ticked. Ticked, each one is marked as not confirmed.</Typography>
                </Box>
              )} />
          </Group>
          <ActionError error={action.error} />
        </Stack>
      </DialogContent>
      <DialogActions sx={{ px: 3, pb: 2 }}>
        <Typography variant="body2" color="text.secondary" sx={{ flexGrow: 1 }}>Each export is recorded in the audit trail.</Typography>
        <Button onClick={onClose}>Cancel</Button>
        <Button variant="contained" disabled={action.busy || ids.length === 0} onClick={run}
          startIcon={action.busy ? <CircularProgress size={16} color="inherit" /> : <FileDownloadOutlined />}>
          {action.busy ? 'Preparing…' : req ? 'Export' : `Export ${ids.length}`}
        </Button>
      </DialogActions>
    </>
  );
}

/** A button that opens the export choices for one requirement, or for a project's requirements. */
export function ExportButton({ req, projectId, label = 'Export', ...button }: Scope & { label?: string } & Omit<ButtonProps, 'onClick'>) {
  const [open, setOpen] = useState(false);
  const close = () => setOpen(false);
  return (
    <>
      <Button variant="outlined" startIcon={<FileDownloadOutlined />} {...button} onClick={() => setOpen(true)}>{label}</Button>
      <Dialog open={open} onClose={close} fullWidth maxWidth="sm">
        <DialogTitle>{req ? `Export ${req.key}` : 'Export requirements'}</DialogTitle>
        {req ? <ExportForm req={req} onClose={close} /> : <ExportForm projectId={projectId ?? ''} onClose={close} />}
      </Dialog>
    </>
  );
}
