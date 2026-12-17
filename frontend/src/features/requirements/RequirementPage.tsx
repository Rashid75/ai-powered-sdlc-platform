import MoreHoriz from '@mui/icons-material/MoreHoriz';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Breadcrumbs from '@mui/material/Breadcrumbs';
import Button from '@mui/material/Button';
import Chip from '@mui/material/Chip';
import Menu from '@mui/material/Menu';
import MenuItem from '@mui/material/MenuItem';
import Stack from '@mui/material/Stack';
import Step from '@mui/material/Step';
import StepButton from '@mui/material/StepButton';
import StepLabel from '@mui/material/StepLabel';
import Stepper from '@mui/material/Stepper';
import Typography from '@mui/material/Typography';
import { useState } from 'react';
import { Link as RouterLink, useParams, useSearchParams } from 'react-router';

import { endpoints } from '../../shared/api/endpoints';
import { useApi } from '../../shared/api/useApi';
import { Loadable, StatusChip } from '../../shared/ui/common';
import { humanize } from '../../shared/ui/format';
import { RequireUser } from '../session/RequireUser';
import { useSession } from '../session/useSession';
import { AnalysisScreen } from './AnalysisScreen';
import {
  lockedByElicitation, MORE_VIEWS, STAGE_LABELS, STAGE_VIEW, STAGES, unconfirmedCount, VIEW_ALIASES, viewStage,
  type TabProps,
} from './shared';
import { ApproveScreen } from './stages/ApproveScreen';
import { ConsolidateScreen } from './stages/ConsolidateScreen';
import { DiscoveryScreen } from './stages/DiscoveryScreen';
import { GenerateScreen } from './stages/GenerateScreen';
import { HandoffScreen } from './stages/HandoffScreen';
import { IntakeScreen } from './stages/IntakeScreen';
import { StakeholdersScreen } from './stages/StakeholdersScreen';
import { ValidateScreen } from './stages/ValidateScreen';
import { AgentsTab } from './tabs/AgentsTab';
import { DocumentsTab } from './tabs/DocumentsTab';
import { ItemsTab } from './tabs/ItemsTab';
import { TraceTab } from './tabs/TraceTab';
import { VersionsTab } from './tabs/VersionsTab';

const SCREENS: Record<string, (p: TabProps) => React.ReactNode> = {
  intake: IntakeScreen,
  analysis: AnalysisScreen,
  stakeholders: StakeholdersScreen,
  discovery: DiscoveryScreen,
  consolidate: ConsolidateScreen,
  generate: GenerateScreen,
  validate: ValidateScreen,
  approve: ApproveScreen,
  handoff: HandoffScreen,
  documents: DocumentsTab,
  items: ItemsTab,
  ai: AgentsTab,
  versions: VersionsTab,
  trace: TraceTab,
};

function MoreMenu({ onPick }: { onPick: (view: string) => void }) {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  return (
    <>
      <Button size="small" startIcon={<MoreHoriz />} onClick={(e) => setAnchor(e.currentTarget)} aria-haspopup="menu">More</Button>
      <Menu anchorEl={anchor} open={Boolean(anchor)} onClose={() => setAnchor(null)}>
        {MORE_VIEWS.map(([key, label]) => (
          <MenuItem key={key} onClick={() => { setAnchor(null); onPick(key); }}>{label}</MenuItem>
        ))}
      </Menu>
    </>
  );
}

function Workspace() {
  const { requirementId = '' } = useParams();
  const { devUser } = useSession();
  const [params, setParams] = useSearchParams();
  const [tick, setTick] = useState(0);
  const state = useApi(() => endpoints.requirement(requirementId), `${requirementId}|${devUser}|${tick}`);
  const onChanged = () => setTick((t) => t + 1);
  const projectId = state.data?.project_id;
  const perms = useApi(
    () => (projectId ? endpoints.projectPermissions(projectId) : Promise.resolve<string[]>([])),
    `${projectId ?? ''}|${devUser}`,
  );
  const can = (permission: string) => perms.data?.includes(permission) ?? false;
  const [qtick, setQtick] = useState(0);
  const questions = useApi(() => endpoints.questions(requirementId), `${requirementId}|${devUser}|${tick}|${qtick}`);
  const unconfirmed = unconfirmedCount(questions.data ?? []);
  return (
    <Loadable state={state}>
      {(req) => {
        // With no view in the URL, open the screen of the stage the requirement is at.
        const raw = params.get('tab') ?? STAGE_VIEW[req.stage] ?? 'intake';
        const asked = SCREENS[VIEW_ALIASES[raw] ?? raw] ? (VIEW_ALIASES[raw] ?? raw) : 'intake';
        // A stage after elicitation stays locked until every question is confirmed (the current
        // stage always opens, so a requirement already past elicitation is never hidden).
        const askedStage = viewStage(asked);
        const locked = (s: string) => s !== req.stage && lockedByElicitation(s, unconfirmed);
        const blocked = askedStage !== undefined && locked(askedStage);
        const view = blocked ? 'discovery' : asked;
        const stage = viewStage(view);
        const Screen = SCREENS[view] ?? IntakeScreen;
        const more = MORE_VIEWS.find(([k]) => k === view)?.[1];
        return (
          <Stack spacing={2}>
            <div>
              <Breadcrumbs aria-label="Breadcrumb" sx={{ mb: 0.5 }}>
                <RouterLink to={`/projects/${req.project_id}`}>Requirements</RouterLink>
                <RouterLink to={`/requirements/${req.id}`}>{req.key}</RouterLink>
                <Typography color="text.primary">{stage ? STAGE_LABELS[stage] : more}</Typography>
              </Breadcrumbs>
              <Stack direction="row" sx={{ alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
                <Typography variant="h1">{req.key} · {req.title}</Typography>
                <StatusChip value={req.status} />
                {req.stage === 'ai_analysis' && <Chip size="small" color="info" variant="outlined" label="AI analysis complete" />}
                <Typography color="text.secondary" sx={{ ml: { md: 'auto' } }}>
                  v{req.current_version_label} {req.is_locked ? 'locked baseline' : humanize(req.status).toLowerCase()} · Owner: {req.owner_name ?? '—'}
                </Typography>
                <MoreMenu onPick={(v) => setParams({ tab: v })} />
              </Stack>
            </div>
            <Stepper nonLinear activeStep={STAGES.indexOf(req.stage)} alternativeLabel sx={{ overflowX: 'auto', py: 1 }}
              aria-label="Requirement stages">
              {STAGES.map((s, i) => (
                <Step key={s} completed={i < STAGES.indexOf(req.stage)} disabled={locked(s)}>
                  {/* Each stage opens its screen; moving the requirement forward is a workflow action on the screen. */}
                  <StepButton onClick={() => setParams({ tab: STAGE_VIEW[s] ?? 'intake' })} disabled={locked(s)}
                    title={locked(s) ? `Locked until all elicitation questions are confirmed (${unconfirmed} left)` : undefined}
                    aria-current={s === stage ? 'step' : undefined}>
                    <StepLabel>{STAGE_LABELS[s] ?? humanize(s)}</StepLabel>
                  </StepButton>
                </Step>
              ))}
            </Stepper>
            {req.status === 'rejected' && <Alert severity="error">This requirement was rejected at sign-off.</Alert>}
            {blocked && askedStage && (
              <Alert severity="info">
                {STAGE_LABELS[askedStage]} opens once every elicitation question is confirmed ({unconfirmed} left).
              </Alert>
            )}
            <Box key={`${view}|${tick}`}>
              <Screen req={req} onChanged={onChanged} can={can} onQuestionsChanged={() => setQtick((t) => t + 1)} />
            </Box>
          </Stack>
        );
      }}
    </Loadable>
  );
}

export function RequirementPage() {
  return <RequireUser><Workspace /></RequireUser>;
}
