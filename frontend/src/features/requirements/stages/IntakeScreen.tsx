import Button from '@mui/material/Button';
import Grid from '@mui/material/Grid';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import { useSearchParams } from 'react-router';

import { Section } from '../../../shared/ui/common';
import { humanize } from '../../../shared/ui/format';
import type { TabProps } from '../shared';
import { DocumentsTab } from '../tabs/DocumentsTab';
import { Facts, StageFooter } from './parts';

/** Stage 1 (mocks 03–04): what was submitted, and its source documents. */
export function IntakeScreen(props: TabProps) {
  const { req } = props;
  const [, setParams] = useSearchParams();
  return (
    <Stack spacing={2}>
      <Grid container spacing={2}>
        <Grid size={{ xs: 12, md: 8 }}>
          <Section title="Submitted requirement">
            <Typography sx={{ whiteSpace: 'pre-wrap' }}>{req.description}</Typography>
            {req.business_objective && (
              <Typography sx={{ mt: 1.5 }}><strong>Business objective:</strong> {req.business_objective}</Typography>
            )}
          </Section>
        </Grid>
        <Grid size={{ xs: 12, md: 4 }}>
          <Section title="Details">
            <Facts rows={[
              ['Type', humanize(req.requirement_type)],
              ['Priority', humanize(req.priority)],
              ['Owner', req.owner_name ?? '—'],
              ['Completeness', `${req.completeness}%`],
            ]} />
          </Section>
        </Grid>
      </Grid>
      <DocumentsTab {...props} />
      <StageFooter summary="The AI analysis reads the description and accepted document statements.">
        <Button variant="contained" onClick={() => setParams({ tab: 'analysis' })}>Go to AI analysis</Button>
      </StageFooter>
    </Stack>
  );
}
