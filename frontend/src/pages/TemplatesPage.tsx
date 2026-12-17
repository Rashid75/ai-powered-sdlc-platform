import Accordion from '@mui/material/Accordion';
import AccordionDetails from '@mui/material/AccordionDetails';
import AccordionSummary from '@mui/material/AccordionSummary';
import Chip from '@mui/material/Chip';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import ExpandMore from '@mui/icons-material/ExpandMore';

import { RequireUser } from '../features/session/RequireUser';
import { endpoints } from '../shared/api/endpoints';
import { useApi } from '../shared/api/useApi';
import { Loadable, Section } from '../shared/ui/common';
import { humanize } from '../shared/ui/format';

function Templates() {
  const templates = useApi(endpoints.templates, 'templates');
  return (
    <Section title="Templates & policies">
      <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
        Each requirement type is governed by an active template version. Changes create a new
        version (audited); requirements keep the version they started with.
      </Typography>
      <Loadable state={templates}>
        {(list) => (
          <div>
            {list.map((t) => (
              <Accordion key={t.id} disableGutters>
                <AccordionSummary expandIcon={<ExpandMore />}>
                  <Typography sx={{ flexGrow: 1 }}>{t.name} <Typography component="span" color="text.secondary">v{t.version}</Typography></Typography>
                  <Chip size="small" label={`Quality ≥ ${t.min_quality_score}`} sx={{ mr: 1 }} />
                </AccordionSummary>
                <AccordionDetails>
                  <Stack spacing={1.5}>
                    <Typography variant="body2">{t.description}</Typography>
                    <Typography variant="body2"><strong>Mandatory sections:</strong> {t.mandatory_sections.map((s) => s.title).join(', ')}</Typography>
                    <Typography variant="body2"><strong>Mandatory stakeholders:</strong> {t.mandatory_stakeholder_roles.map(humanize).join(', ')}</Typography>
                    <Typography variant="body2"><strong>Approvers (MFA sign-off):</strong> {t.approval_roles.map(humanize).join(', ')}</Typography>
                    <Typography variant="body2"><strong>Question bank:</strong> {t.question_bank.length} questions</Typography>
                    <Stack direction="row" sx={{ gap: 1, flexWrap: 'wrap' }}>
                      {Object.entries(t.ai_authority).map(([k, v]) => (
                        <Chip key={k} size="small" variant="outlined" color={v ? 'success' : 'default'}
                          label={`AI ${humanize(k).toLowerCase()}: ${v ? 'allowed' : 'not allowed'}`} />
                      ))}
                    </Stack>
                  </Stack>
                </AccordionDetails>
              </Accordion>
            ))}
          </div>
        )}
      </Loadable>
    </Section>
  );
}

export function TemplatesPage() {
  return <RequireUser><Templates /></RequireUser>;
}
