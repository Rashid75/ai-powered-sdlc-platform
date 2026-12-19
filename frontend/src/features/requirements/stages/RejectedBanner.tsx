import Alert from '@mui/material/Alert';
import AlertTitle from '@mui/material/AlertTitle';
import Typography from '@mui/material/Typography';
import { endpoints } from '../../../shared/api/endpoints';
import { useApi } from '../../../shared/api/useApi';
import { humanize } from '../../../shared/ui/format';

/** Shown on every tab of a rejected requirement: who rejected it, when, and why. */
export function RejectedBanner({ reqId }: { reqId: string }) {
  const reviews = useApi(() => endpoints.reviews(reqId), reqId);
  const rejection = (reviews.data ?? []).find((r) => r.kind !== 'review' && r.decision === 'rejected');
  return (
    <Alert severity="error" role="alert">
      <AlertTitle>
        {rejection
          ? `Rejected at sign-off by ${rejection.reviewer_name ?? 'an approver'} (${humanize(rejection.role)})`
          : 'Rejected at sign-off'}
        {rejection?.decided_at ? ` on ${new Date(rejection.decided_at).toLocaleString()}` : ''}
      </AlertTitle>
      {rejection?.comment && (
        <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap', mb: 1 }}>{rejection.comment}</Typography>
      )}
      <Typography variant="body2">
        This requirement is closed and can no longer be changed. To take the work forward, create a new requirement.
      </Typography>
    </Alert>
  );
}
