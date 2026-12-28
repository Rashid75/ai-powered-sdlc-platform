import Alert from '@mui/material/Alert';

import { humanize } from '../../shared/ui/format';
import type { signOffGaps } from './memberRoles';

/** Why a requirement could get stuck at review or sign-off with the people in the project now. */
export function SignOffGap({ gaps }: { gaps: ReturnType<typeof signOffGaps> }) {
  return gaps.map(({ role, only }) => (
    <Alert key={role} severity={only ? 'info' : 'warning'} sx={{ my: 1 }}>
      {only
        ? <><strong>{only} is the only {humanize(role)}.</strong> Nobody can sign off a requirement they own, so either add a
          second {humanize(role)}, or let someone other than {only} own the requirements.</>
        : <><strong>Nobody is a {humanize(role)}.</strong> Every requirement needs one to sign it off, and it cannot be its owner.</>}
    </Alert>
  ));
}
