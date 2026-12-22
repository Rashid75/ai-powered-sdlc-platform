import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Stack from '@mui/material/Stack';
import { useState } from 'react';
import { useParams, useSearchParams } from 'react-router';

import { usePageCrumbs } from '../../app/layout/crumbs';
import { endpoints } from '../../shared/api/endpoints';
import { useApi } from '../../shared/api/useApi';
import type { Requirement } from '../../shared/api/types';
import { Loadable } from '../../shared/ui/common';
import { humanize } from '../../shared/ui/format';
import { RequireUser } from '../session/RequireUser';
import { useSession } from '../session/useSession';
import { AnalysisScreen } from './AnalysisScreen';
import { ReviewDocument } from './ReviewDocument';
import {
  lockedByElicitation, lockedByProgress, MORE_VIEWS, STAGE_LABELS, STAGE_VIEW, STAGES, unconfirmedCount, VIEW_ALIASES, viewStage,
  type TabProps,
} from './shared';
import { ApproveScreen } from './stages/ApproveScreen';
import { RejectedBanner } from './stages/RejectedBanner';
import { ConsolidateScreen } from './stages/ConsolidateScreen';
import { DiscoveryScreen } from './stages/DiscoveryScreen';
import { GenerateScreen } from './stages/GenerateScreen';
import { HandoffScreen } from './stages/HandoffScreen';
import { IntakeScreen } from './stages/IntakeScreen';
import { StakeholdersScreen } from './stages/StakeholdersScreen';
import { ValidateScreen } from './stages/ValidateScreen';
import { AgentsTab } from './tabs/AgentsTab';
import { ItemsTab } from './tabs/ItemsTab';
import { SourceDocumentsTab } from './tabs/SourceDocumentsTab';
import { TraceTab } from './tabs/TraceTab';
import { VersionsTab } from './tabs/VersionsTab';
import { Lifecycle, RequirementHeader, StageHeader } from './WorkspaceHeader';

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
  documents: SourceDocumentsTab,
  review: ReviewDocument,
  items: ItemsTab,
  ai: AgentsTab,
  versions: VersionsTab,
  trace: TraceTab,
};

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
  // Which screen to show, and which stages are locked (also needed for the top-bar breadcrumb).
  const resolve = (req: Requirement) => {
    // With no view in the URL, open the screen of the stage the requirement is at.
    const raw = params.get('tab') ?? STAGE_VIEW[req.stage] ?? 'intake';
    const asked = SCREENS[VIEW_ALIASES[raw] ?? raw] ? (VIEW_ALIASES[raw] ?? raw) : 'intake';
    // Stages after the current one stay locked until its required step is done; stages after
    // elicitation also stay locked while any question is unconfirmed. The current stage always opens.
    const askedStage = viewStage(asked);
    const byQuestions = (s: string) => s !== req.stage && lockedByElicitation(s, unconfirmed);
    const locked = (s: string) => lockedByProgress(s, req) || byQuestions(s);
    const why = (s: string) => byQuestions(s)
      ? `opens once every elicitation question is confirmed (${unconfirmed} left)`
      : `opens once ${STAGE_LABELS[req.stage] ?? humanize(req.stage)} is complete`;
    const blocked = askedStage !== undefined && locked(askedStage);
    const view = blocked ? (byQuestions(askedStage) ? 'discovery' : STAGE_VIEW[req.stage] ?? 'intake') : asked;
    const stage = viewStage(view);
    const label = stage ? STAGE_LABELS[stage] : view === 'review' ? 'Review document' : MORE_VIEWS.find(([k]) => k === view)?.[1];
    return { askedStage, locked, why, blocked, view, stage, label: label ?? '' };
  };
  const resolved = state.data ? resolve(state.data) : undefined;
  usePageCrumbs(state.data && resolved
    ? [{ label: state.data.key, to: `/requirements/${state.data.id}` }, { label: resolved.label }]
    : null);
  const open = (view: string) => setParams({ tab: view });

  return (
    <Loadable state={state}>
      {(req) => {
        const { askedStage, locked, why, blocked, view, stage } = resolve(req);
        const Screen = SCREENS[view] ?? IntakeScreen;
        const next = stage ? STAGES[STAGES.indexOf(stage) + 1] : undefined;
        return (
          <Stack spacing={3}>
            <RequirementHeader req={req} onOpen={open} canDelete={can('project.manage')} />
            <Lifecycle req={req} viewing={stage} locked={locked} why={why}
              onPick={(s) => open(STAGE_VIEW[s] ?? 'intake')} />
            {req.status === 'rejected' && <RejectedBanner reqId={req.id} />}
            {blocked && askedStage && (
              <Alert severity="info">
                {STAGE_LABELS[askedStage]} {why(askedStage)}.
              </Alert>
            )}
            {stage && (
              <StageHeader req={req} stage={stage} nextOpen={next !== undefined && !locked(next)}
                onNext={(s) => open(STAGE_VIEW[s] ?? 'intake')} />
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
