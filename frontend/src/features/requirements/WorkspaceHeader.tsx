import ArrowForward from '@mui/icons-material/ArrowForward';
import AssignmentTurnedInOutlined from '@mui/icons-material/AssignmentTurnedInOutlined';
import Check from '@mui/icons-material/Check';
import FileDownloadOutlined from '@mui/icons-material/FileDownloadOutlined';
import LockOutlined from '@mui/icons-material/LockOutlined';
import MoreHoriz from '@mui/icons-material/MoreHoriz';
import DeleteOutlined from '@mui/icons-material/DeleteOutlined';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import ButtonBase from '@mui/material/ButtonBase';
import Chip from '@mui/material/Chip';
import Divider from '@mui/material/Divider';
import IconButton from '@mui/material/IconButton';
import Menu from '@mui/material/Menu';
import MenuItem from '@mui/material/MenuItem';
import Paper from '@mui/material/Paper';
import Stack from '@mui/material/Stack';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import { useState } from 'react';
import { useNavigate } from 'react-router';

import { endpoints } from '../../shared/api/endpoints';
import type { Requirement } from '../../shared/api/types';
import { humanize } from '../../shared/ui/format';
import { DeleteRequirementDialog } from './RequirementDeletion';
import { deleteBlocker, MORE_VIEWS, STAGE_LABELS, STAGE_PURPOSE, STAGES } from './shared';

const STATUS_TONE: Record<string, { color: string; bg: string; border: string }> = {
  approved: { color: '#067647', bg: '#ECFDF3', border: '#ABEFC6' },
  rejected: { color: '#B42318', bg: '#FEF3F2', border: '#FECDCA' },
  in_review: { color: '#B54708', bg: '#FFFAEB', border: '#FEDF89' },
};
const NEUTRAL = { color: '#344054', bg: '#F9FAFB', border: '#EAECF0' };

function StatusPill({ status }: { status?: string }) {
  const tone = (status && STATUS_TONE[status]) || NEUTRAL;
  return (
    <Box component="span" sx={{
      display: 'inline-flex', alignItems: 'center', gap: 0.75, px: 1, py: 0.25, borderRadius: 99, fontSize: 13, fontWeight: 600,
      color: tone.color, bgcolor: tone.bg, border: `1px solid ${tone.border}`,
    }}>
      <Box component="span" sx={{ width: 6, height: 6, borderRadius: '50%', bgcolor: tone.color }} />
      {humanize(status ?? '')}
    </Box>
  );
}

function download(filename: string, text: string) {
  const url = URL.createObjectURL(new Blob([text], { type: 'text/markdown' }));
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

/** Key, status, title and the requirement-wide actions. */
export function RequirementHeader({ req, onOpen, canDelete = false }: {
  req: Requirement; onOpen: (view: string) => void; canDelete?: boolean;
}) {
  const navigate = useNavigate();
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const [deleting, setDeleting] = useState(false);
  const blocker = deleteBlocker(req);
  const [busy, setBusy] = useState(false);
  const exportIt = async () => {
    setBusy(true);
    try {
      download(`${req.key}-v${req.current_version_label}.md`, await endpoints.exportMarkdown(req.id));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Stack direction={{ xs: 'column', md: 'row' }} sx={{ gap: 2, alignItems: { md: 'flex-end' } }}>
      <Box sx={{ flexGrow: 1, minWidth: 0 }}>
        <Stack direction="row" sx={{ alignItems: 'center', gap: 1, flexWrap: 'wrap', mb: 1 }}>
          <Typography component="span" sx={{ color: 'primary.main', fontWeight: 700, fontSize: 15 }}>{req.key}</Typography>
          <StatusPill status={req.status} />
          {req.stage === 'ai_analysis' && <Chip size="small" color="info" variant="outlined" label="AI analysis complete" />}
          {req.is_locked && (
            <Chip size="small" variant="outlined" icon={<LockOutlined sx={{ fontSize: 14 }} />}
              label={`Baseline v${req.current_version_label} locked`} />
          )}
        </Stack>
        <Typography variant="h1" sx={{ fontSize: { xs: '1.6rem', md: '2rem' } }}>{req.title}</Typography>
        <Typography color="text.secondary" sx={{ mt: 0.75 }}>
          {humanize(req.requirement_type ?? '')} · {humanize(req.priority ?? '')} priority · Owned by {req.owner_name ?? '—'}
        </Typography>
      </Box>
      <Stack direction="row" spacing={1.25} sx={{ flexShrink: 0 }}>
        <Button variant="outlined" color="inherit" startIcon={<AssignmentTurnedInOutlined />} onClick={() => onOpen('versions')}
          sx={{ borderColor: 'divider', bgcolor: 'background.paper', px: 2, py: 1 }}>
          View audit trail
        </Button>
        <Button variant="outlined" color="inherit" startIcon={<FileDownloadOutlined />} disabled={busy} onClick={() => void exportIt()}
          sx={{ borderColor: 'divider', bgcolor: 'background.paper', px: 2, py: 1 }}>
          {req.is_locked ? 'Export baseline' : 'Export draft'}
        </Button>
        <IconButton aria-label="More" aria-haspopup="menu" onClick={(e) => setAnchor(e.currentTarget)}
          sx={{ border: 1, borderColor: 'divider', borderRadius: 2, bgcolor: 'background.paper', width: 44 }}>
          <MoreHoriz />
        </IconButton>
        <Menu anchorEl={anchor} open={Boolean(anchor)} onClose={() => setAnchor(null)}>
          {MORE_VIEWS.map(([key, label]) => (
            <MenuItem key={key} onClick={() => { setAnchor(null); onOpen(key); }}>{label}</MenuItem>
          ))}
          {canDelete && <Divider />}
          {canDelete && (
            <Tooltip title={blocker ?? ''} placement="left">
              <span>
                <MenuItem disabled={Boolean(blocker)} sx={{ color: 'error.main' }}
                  onClick={() => { setAnchor(null); setDeleting(true); }}>
                  <DeleteOutlined fontSize="small" sx={{ mr: 1 }} /> Delete requirement
                </MenuItem>
              </span>
            </Tooltip>
          )}
        </Menu>
        {canDelete && (
          <DeleteRequirementDialog req={req} open={deleting} onClose={() => setDeleting(false)}
            onDeleted={() => void navigate(`/projects/${req.project_id}`)} />
        )}
      </Stack>
    </Stack>
  );
}

/** The nine stages as a segmented bar: done (check), current (accent bar), locked (greyed). */
export function Lifecycle({ req, viewing, locked, why, onPick }: {
  req: Requirement;
  viewing?: string;
  locked: (stage: string) => boolean;
  why: (stage: string) => string;
  onPick: (stage: string) => void;
}) {
  const current = STAGES.indexOf(req.stage);
  return (
    <Paper variant="outlined" sx={{ p: { xs: 2, md: 3 }, borderRadius: 4 }}>
      <Stack direction="row" sx={{ alignItems: 'baseline', justifyContent: 'space-between', gap: 1, flexWrap: 'wrap', mb: 2.5 }}>
        <Typography variant="h3" component="h2">Requirement lifecycle</Typography>
        <Typography variant="body2" color="text.secondary">
          <Box component="strong" sx={{ color: 'text.primary' }}>{current} of {STAGES.length}</Box> stages complete
          {' · '}{STAGE_LABELS[req.stage]} in progress
        </Typography>
      </Stack>
      <Box role="tablist" aria-label="Requirement stages" sx={{
        display: 'grid', gridTemplateColumns: `repeat(${STAGES.length}, minmax(104px, 1fr))`, columnGap: 1.5, overflowX: 'auto', scrollbarWidth: 'thin',
      }}>
        {STAGES.map((s, i) => {
          const done = i < current;
          const isCurrent = i === current;
          const isLocked = locked(s);
          const selected = s === viewing;
          const bar = isCurrent ? 'primary.main' : done ? 'text.primary' : 'divider';
          const button = (
            <ButtonBase role="tab" aria-selected={selected} disabled={isLocked} onClick={() => onPick(s)}
              sx={{ display: 'block', width: '100%', textAlign: 'left', pb: 0.5, '&.Mui-disabled': { opacity: 0.55 } }}>
              <Box sx={{ height: 3, borderRadius: 2, bgcolor: bar, mb: 1.5 }} />
              <Stack direction="row" spacing={0.75} sx={{ alignItems: 'center' }}>
                {done && <Check sx={{ fontSize: 16, color: 'text.secondary' }} />}
                {isLocked && <LockOutlined sx={{ fontSize: 14, color: 'text.disabled' }} />}
                <Typography component="span" sx={{
                  fontSize: 13.5, whiteSpace: 'nowrap',
                  fontWeight: selected || isCurrent ? 700 : 500,
                  color: selected ? 'primary.main' : isLocked ? 'text.disabled' : 'text.primary',
                }}>
                  {STAGE_LABELS[s]}
                </Typography>
              </Stack>
            </ButtonBase>
          );
          return isLocked ? (
            <Tooltip key={s} title={`${STAGE_LABELS[s]} ${why(s)}`}><span>{button}</span></Tooltip>
          ) : <Box key={s}>{button}</Box>;
        })}
      </Box>
    </Paper>
  );
}

/** "Stage N of 9", the stage name with its state, what happens here, and the way to the next stage. */
export function StageHeader({ req, stage, nextOpen, onNext }: {
  req: Requirement; stage: string; nextOpen: boolean; onNext: (stage: string) => void;
}) {
  const i = STAGES.indexOf(stage);
  const current = STAGES.indexOf(req.stage);
  const next = STAGES[i + 1];
  const state = i < current ? 'Complete' : i === current ? 'In progress' : 'Locked';
  return (
    <Stack direction={{ xs: 'column', md: 'row' }} sx={{ gap: 2, alignItems: { md: 'flex-end' } }}>
      <Box sx={{ flexGrow: 1 }}>
        <Typography variant="overline" color="text.secondary">Stage {i + 1} of {STAGES.length}</Typography>
        <Stack direction="row" spacing={1.25} sx={{ alignItems: 'center' }}>
          <Typography variant="h2" component="h2" sx={{ fontSize: '1.6rem', fontWeight: 700 }}>{STAGE_LABELS[stage]}</Typography>
          <Chip size="small" variant="outlined" label={state}
            icon={state === 'Complete' ? <Check sx={{ fontSize: 14 }} /> : undefined}
            color={state === 'Complete' ? 'success' : state === 'In progress' ? 'primary' : 'default'} />
        </Stack>
        <Typography color="text.secondary" sx={{ mt: 0.5 }}>{STAGE_PURPOSE[stage]}</Typography>
      </Box>
      {next && (
        <Button variant="outlined" endIcon={<ArrowForward />} disabled={!nextOpen} onClick={() => onNext(next)}
          sx={{ px: 2.5, py: 1.1, borderWidth: 2, '&:hover': { borderWidth: 2 }, flexShrink: 0 }}>
          Next stage: {STAGE_LABELS[next]}
        </Button>
      )}
    </Stack>
  );
}
