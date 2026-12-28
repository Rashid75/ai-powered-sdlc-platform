import Alert from '@mui/material/Alert';
import AlertTitle from '@mui/material/AlertTitle';
import Button from '@mui/material/Button';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import { useState } from 'react';
import { Link as RouterLink } from 'react-router';

import { endpoints } from '../../shared/api/endpoints';
import type { Requirement } from '../../shared/api/types';
import { ActionError } from '../../shared/ui/common';
import { humanize } from '../../shared/ui/format';
import { useAction } from '../../shared/ui/useAction';
import { ChangeOwnerDialog } from './ChangeOwner';
import type { ReviewerProblem } from './reviewerCheck';

/** Says early that nobody can review or sign off, why, and what fixes it. */
export function ReviewerWarning({ req, problem, can, onFixed }: {
  req: Requirement; problem: ReviewerProblem; can: (permission: string) => boolean; onFixed: () => void;
}) {
  const [changing, setChanging] = useState(false);
  const action = useAction();
  const { uncovered, addable, betterOwners } = problem;
  const roles = uncovered.map(humanize).join(', ');
  return (
    <Alert severity="warning">
      <AlertTitle>{problem.noReviewer ? 'Nobody can review this requirement yet' : 'Nobody can sign off this requirement yet'}</AlertTitle>
      <Typography variant="body2">
        {req.owner_name ?? 'The owner'} owns {req.key}, and an owner cannot review or sign off their own requirement.
        {uncovered.length > 0 && ` No one else in this project has the role ${roles}, which must sign it off.`}
        {uncovered.length === 0 && addable.length > 0 && ' Add one of the approvers below as a stakeholder.'}
      </Typography>
      <Stack direction="row" sx={{ gap: 1, flexWrap: 'wrap', mt: 1 }}>
        {can('stakeholder.manage') && addable.map(({ member, role }) => (
          <Button key={member.user_id} size="small" variant="outlined" disabled={action.busy}
            onClick={() => void action.run(() => endpoints.assign(req.id, { user_id: member.user_id, role }), onFixed)}>
            Add {member.display_name} as {humanize(role)}
          </Button>
        ))}
        {can('requirement.edit') && betterOwners.length > 0 && (
          <Button size="small" variant="outlined" onClick={() => setChanging(true)}>Change owner</Button>
        )}
        {uncovered.length > 0 && (
          <Button size="small" component={RouterLink} to={`/projects/${req.project_id}?tab=members`}>Open project members</Button>
        )}
      </Stack>
      <ActionError error={action.error} />
      {changing && (
        <ChangeOwnerDialog req={req} suggested={betterOwners.map((m) => m.user_id)} onClose={() => setChanging(false)}
          onSaved={() => { setChanging(false); onFixed(); }} />
      )}
    </Alert>
  );
}
