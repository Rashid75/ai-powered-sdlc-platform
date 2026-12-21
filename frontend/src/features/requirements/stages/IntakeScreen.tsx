import ArrowForward from '@mui/icons-material/ArrowForward';
import BoltOutlined from '@mui/icons-material/BoltOutlined';
import ContentCopyOutlined from '@mui/icons-material/ContentCopyOutlined';
import GppGoodOutlined from '@mui/icons-material/GppGoodOutlined';
import ShieldOutlined from '@mui/icons-material/ShieldOutlined';
import SmartToyOutlined from '@mui/icons-material/SmartToyOutlined';
import Avatar from '@mui/material/Avatar';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Chip from '@mui/material/Chip';
import Divider from '@mui/material/Divider';
import Grid from '@mui/material/Grid';
import LinearProgress from '@mui/material/LinearProgress';
import Paper from '@mui/material/Paper';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import { useState } from 'react';
import { useSearchParams } from 'react-router';

import { endpoints } from '../../../shared/api/endpoints';
import { useApi } from '../../../shared/api/useApi';
import { humanize } from '../../../shared/ui/format';
import type { TabProps } from '../shared';
import { EditObjective } from '../EditObjective';
import { DocumentsTab } from '../tabs/DocumentsTab';

const card = { p: { xs: 2.5, md: 3.5 }, borderRadius: 4 } as const;

/** A labelled value in a side card, with a hairline under it. */
function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <Box sx={{ pb: 2, borderBottom: 1, borderColor: 'divider' }}>
      <Typography sx={{ fontWeight: 600, fontSize: 14.5, mb: 0.5 }}>{label}</Typography>
      <Typography variant="body2" color="text.secondary" component="div">{children}</Typography>
    </Box>
  );
}

/** What the project's classification allows for AI processing (enforced by the AI routing rules). */
const AI_RULE: Record<string, string> = {
  public: 'Any enabled AI provider may process it.',
  internal: 'Only AI providers approved for internal data may process it.',
  confidential: 'Only AI providers approved for confidential data, or the local rules engine.',
  restricted: 'Only AI providers approved for restricted data, or the local rules engine.',
};
const CLASS_TONE: Record<string, 'default' | 'info' | 'warning' | 'error'> = {
  public: 'default', internal: 'info', confidential: 'warning', restricted: 'error',
};

function initials(name: string) {
  return name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]?.toUpperCase()).join('');
}

function Person({ name, role, icon }: { name: string; role: string; icon?: React.ReactNode }) {
  return (
    <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center' }}>
      <Avatar sx={{ width: 40, height: 40, fontSize: 15, fontWeight: 600, bgcolor: '#F2F4F7', color: 'text.primary' }}>
        {icon ?? initials(name)}
      </Avatar>
      <div>
        <Typography sx={{ fontWeight: 600, fontSize: 14.5 }}>{name}</Typography>
        <Typography variant="body2" color="text.secondary">{role}</Typography>
      </div>
    </Stack>
  );
}

/** Stage 1: what was submitted, its source documents, and who is involved. */
export function IntakeScreen(props: TabProps) {
  const { req, can, onChanged } = props;
  const canEdit = can('requirement.edit') && !req.is_locked;
  const [, setParams] = useSearchParams();
  const project = useApi(() => endpoints.project(req.project_id), req.project_id);
  const reviews = useApi(() => endpoints.reviews(req.id), `${req.id}|r`);
  const [copied, setCopied] = useState(false);
  const signoff = (reviews.data ?? []).find((r) => r.kind === 'signoff' && r.decision === 'approved');
  const classification = project.data?.data_classification;

  // Statements nobody has decided on yet would be left out of the analysis, so they come first.
  const toAnalysis = async () => {
    const docs = req.stage === 'intake' && !req.is_locked ? await endpoints.documents(req.id).catch(() => []) : [];
    setParams({ tab: docs.some((d) => d.pending > 0 || d.status === 'failed') ? 'review' : 'analysis' });
  };

  const copy = () => {
    const text = [req.description, req.business_objective && `Business objective: ${req.business_objective}`].filter(Boolean).join('\n\n');
    void navigator.clipboard?.writeText(text).then(() => { setCopied(true); window.setTimeout(() => setCopied(false), 2000); });
  };

  return (
    <Grid container spacing={3}>
      <Grid size={{ xs: 12, lg: 8 }}>
        <Stack spacing={3}>
          <Paper variant="outlined" sx={card}>
            <Stack direction="row" sx={{ alignItems: 'center', mb: 2.5 }}>
              <Typography variant="h3" component="h3" sx={{ flexGrow: 1, fontSize: 17 }}>Submitted requirement</Typography>
              <Button color="inherit" size="small" startIcon={<ContentCopyOutlined fontSize="small" />} onClick={copy}>
                {copied ? 'Copied' : 'Copy text'}
              </Button>
            </Stack>
            <Typography variant="body2" color="text.secondary" sx={{ fontWeight: 500, mb: 0.75 }}>Description</Typography>
            <Typography sx={{ whiteSpace: 'pre-wrap', fontSize: 17, lineHeight: 1.65 }}>{req.description}</Typography>
            {(req.business_objective || canEdit) && (
              <>
                <Divider sx={{ my: 2.5 }} />
                <Stack direction="row" sx={{ alignItems: 'center', mb: 0.75 }}>
                  <Typography variant="body2" color="text.secondary" sx={{ fontWeight: 500, flexGrow: 1 }}>Business objective</Typography>
                  {canEdit && <EditObjective req={req} onSaved={onChanged} />}
                </Stack>
                {req.business_objective
                  ? <Typography sx={{ whiteSpace: 'pre-wrap' }}>{req.business_objective}</Typography>
                  : <Typography color="text.secondary">Not set yet. The quality check counts a missing objective as an issue.</Typography>}
              </>
            )}
            <Stack direction="row" spacing={2} sx={{ mt: 3, p: 2, borderRadius: 3, border: 1, borderColor: 'divider', bgcolor: '#F9FAFB' }}>
              <Box sx={{ width: 40, height: 40, flexShrink: 0, display: 'grid', placeItems: 'center', borderRadius: 2.5, border: 1, borderColor: 'divider', bgcolor: 'background.paper' }}>
                <GppGoodOutlined fontSize="small" />
              </Box>
              <div>
                <Typography sx={{ fontWeight: 600 }}>Synthetic data only</Typography>
                <Typography variant="body2" color="text.secondary">
                  Do not paste or attach production customer, employee or account records. Use synthetic or anonymised examples.
                </Typography>
              </div>
            </Stack>
          </Paper>

          <DocumentsTab {...props} />

          <Paper sx={{ ...card, bgcolor: '#0B1020', color: '#FFFFFF', border: 0 }}>
            <Stack direction={{ xs: 'column', md: 'row' }} spacing={2.5} sx={{ alignItems: { md: 'center' } }}>
              <Box sx={{ width: 56, height: 56, flexShrink: 0, display: 'grid', placeItems: 'center', borderRadius: 3, bgcolor: 'primary.main' }}>
                <BoltOutlined />
              </Box>
              <Box sx={{ flexGrow: 1 }}>
                <Typography sx={{ fontWeight: 700, fontSize: 17 }}>
                  {req.stage === 'intake' ? 'Ready for AI analysis' : 'Intake is complete'}
                </Typography>
                <Typography sx={{ color: 'rgba(255,255,255,0.75)', fontSize: 14.5 }}>
                  The analysis reads the description and accepted document statements. Its output is advisory until an analyst accepts it.
                </Typography>
              </Box>
              <Button variant="contained" size="large" endIcon={<ArrowForward />} onClick={() => void toAnalysis()}
                sx={{ flexShrink: 0, px: 3, py: 1.4, borderRadius: 3 }}>
                {req.stage === 'intake' ? 'Continue to AI analysis' : 'Go to AI analysis'}
              </Button>
            </Stack>
          </Paper>
        </Stack>
      </Grid>

      <Grid size={{ xs: 12, lg: 4 }}>
        <Stack spacing={3}>
          <Paper variant="outlined" sx={card}>
            <Typography variant="h3" component="h3" sx={{ fontSize: 17, mb: 3 }}>Details</Typography>
            <Box sx={{ display: 'grid', gridTemplateColumns: '1fr 1fr', columnGap: 2, rowGap: 3 }}>
              <Field label="Type">{humanize(req.requirement_type)}</Field>
              <Field label="Priority">{humanize(req.priority)}</Field>
              <Field label="Owner">{req.owner_name ?? '—'}</Field>
              <Field label="Baseline">v{req.current_version_label}, {req.is_locked ? 'locked' : 'draft'}</Field>
            </Box>
            <Typography sx={{ fontWeight: 600, fontSize: 14.5, mt: 3, mb: 1 }}>Completeness</Typography>
            <Stack direction="row" spacing={2} sx={{ alignItems: 'center' }}>
              <LinearProgress variant="determinate" value={req.completeness} aria-label="Completeness"
                sx={{ flexGrow: 1, height: 8, bgcolor: 'primary.light' }} />
              <Typography variant="body2" sx={{ fontWeight: 600 }}>{req.completeness}%</Typography>
            </Stack>
          </Paper>

          <Paper variant="outlined" sx={card}>
            <Stack direction="row" sx={{ alignItems: 'center', mb: 3 }}>
              <Typography variant="h3" component="h3" sx={{ fontSize: 17, flexGrow: 1 }}>Data handling</Typography>
              {classification && (
                <Chip size="small" variant="outlined" color={CLASS_TONE[classification] ?? 'default'}
                  icon={<ShieldOutlined sx={{ fontSize: 14 }} />} label={humanize(classification)} />
              )}
            </Stack>
            <Stack spacing={2.5}>
              <Field label="Project classification">{classification ? humanize(classification) : '—'}</Field>
              <Field label="AI processing">{(classification && AI_RULE[classification]) ?? '—'}</Field>
              <Field label="Hosting region">Not recorded on the platform yet</Field>
            </Stack>
          </Paper>

          <Paper variant="outlined" sx={card}>
            <Typography variant="h3" component="h3" sx={{ fontSize: 17, mb: 2.5 }}>Roles</Typography>
            <Stack spacing={2.25}>
              <Person name={req.owner_name ?? 'Owner'} role="Owner, accepts AI output" />
              {signoff
                ? <Person name={signoff.reviewer_name ?? 'Approver'} role={`Approved baseline v${signoff.version_label}`} />
                : <Person name="Approver" role="Not signed off yet" icon="—" />}
              <Person name="AI assistant" role="Advisory only, no approval rights"
                icon={<SmartToyOutlined fontSize="small" sx={{ color: 'primary.main' }} />} />
            </Stack>
          </Paper>
        </Stack>
      </Grid>
    </Grid>
  );
}
