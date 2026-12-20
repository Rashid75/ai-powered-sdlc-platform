import Cancel from '@mui/icons-material/Cancel';
import CheckCircle from '@mui/icons-material/CheckCircle';
import RemoveCircleOutline from '@mui/icons-material/RemoveCircleOutlineOutlined';
import Alert from '@mui/material/Alert';
import Button from '@mui/material/Button';
import FormControlLabel from '@mui/material/FormControlLabel';
import Grid from '@mui/material/Grid';
import List from '@mui/material/List';
import ListItem from '@mui/material/ListItem';
import ListItemIcon from '@mui/material/ListItemIcon';
import ListItemText from '@mui/material/ListItemText';
import Radio from '@mui/material/Radio';
import RadioGroup from '@mui/material/RadioGroup';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import { useState } from 'react';
import { useNavigate } from 'react-router';

import { endpoints } from '../../../shared/api/endpoints';
import type { Decision, Handoff, Item, TraceRow } from '../../../shared/api/types';
import { useApi } from '../../../shared/api/useApi';
import { ActionError, Loadable, Section } from '../../../shared/ui/common';
import { useAction } from '../../../shared/ui/useAction';
import type { TabProps } from '../shared';
import { ComingLater, LaterPanel, StageFooter } from './parts';

interface Data { items: Item[]; decisions: Decision[]; trace: TraceRow[]; handoffs: Handoff[] }

type Line = { label: string; detail: string; state: 'ok' | 'missing' | 'later'; open?: string };

function PackageLine({ line, onOpen }: { line: Line; onOpen: (tab: string) => void }) {
  const icon = line.state === 'ok' ? <CheckCircle color="success" fontSize="small" />
    : line.state === 'later' ? <RemoveCircleOutline color="disabled" fontSize="small" />
      : <Cancel color="error" fontSize="small" />;
  return (
    <ListItem disableGutters secondaryAction={line.open && <Button size="small" onClick={() => line.open && onOpen(line.open)}>Open</Button>}>
      <ListItemIcon sx={{ minWidth: 32 }}>{icon}</ListItemIcon>
      <ListItemText primary={line.label} secondary={line.detail} />
    </ListItem>
  );
}

function Screen({ data, refresh, ...props }: { data: Data; refresh: () => void } & TabProps) {
  const { req, can, onChanged } = props;
  const navigate = useNavigate();
  const action = useAction();
  const [next, setNext] = useState('prototype');
  const [notes, setNotes] = useState('');
  const live = data.items.filter((i) => i.confirmation_state !== 'rejected');
  const n = (t: string) => live.filter((i) => i.item_type === t).length;
  const stories = live.filter((i) => i.item_type === 'user_story');
  const withAc = stories.filter((s) => live.some((i) => i.parent_id === s.id)).length;
  // Tests are linked in a later phase, so only a story without criteria counts as untraced here.
  const untraced = data.trace.filter((r) => !r.criterion_key).length;
  const assumptions = live.filter((i) => i.item_type === 'assumption');
  const handedOff = data.handoffs.length > 0;
  const lines: Line[] = [
    { label: 'User stories with acceptance criteria', detail: `${withAc} of ${stories.length} stories`, state: stories.length > 0 && withAc === stories.length ? 'ok' : 'missing', open: 'generate' },
    { label: 'NFRs and constraints', detail: `${n('nfr')} NFRs, ${n('constraint')} constraints`, state: 'ok', open: 'generate' },
    { label: 'Business rules and edge cases', detail: `${n('business_rule')} rules, ${n('edge_case')} edge cases`, state: 'ok', open: 'generate' },
    { label: 'Decision log', detail: `${data.decisions.length} decisions`, state: 'ok', open: 'consolidate' },
    { label: 'Traceability', detail: untraced > 0 ? `${untraced} ${untraced === 1 ? 'story has' : 'stories have'} no acceptance criteria` : 'Stories linked to their acceptance criteria; tests come in a later phase', state: untraced > 0 ? 'missing' : 'ok', open: 'trace' },
    { label: 'Delivery tool', detail: 'Not connected yet; not required to hand off', state: 'later' },
  ];
  if (!req.is_locked || req.status !== 'approved') {
    return (
      <Alert severity="info" action={<Button onClick={() => navigate('?tab=approve')}>Go to approval</Button>}>
        Handoff opens once the baseline is approved and locked.
      </Alert>
    );
  }
  const label = next === 'prototype' ? 'UI/UX prototype first' : 'Straight to build';
  return (
    <Stack spacing={2}>
      <Alert severity="success">
        Baseline v{req.current_version_label} approved and locked.{handedOff && ' Handed off to architecture and delivery.'}
      </Alert>
      <Grid container spacing={2}>
        <Grid size={{ xs: 12, md: 7 }}>
          <Section title="Requirement package">
            <List dense disablePadding aria-label="Requirement package">
              {lines.map((l) => <PackageLine key={l.label} line={l} onOpen={(t) => navigate(`?tab=${t}`)} />)}
            </List>
            <Stack direction="row" spacing={1} sx={{ mt: 1 }}>
              <Button size="small" variant="outlined" onClick={() => void endpoints.exportMarkdown(req.id).then((md) => {
                const url = URL.createObjectURL(new Blob([md], { type: 'text/markdown' }));
                const a = document.createElement('a');
                a.href = url; a.download = `${req.key}-v${req.current_version_label}.md`; a.click();
                URL.revokeObjectURL(url);
              })}>
                Export (Markdown)
              </Button>
              <ComingLater size="small" label="Export PDF" />
              <Button size="small" onClick={() => navigate('?tab=versions')}>Compare versions</Button>
            </Stack>
          </Section>
        </Grid>
        <Grid size={{ xs: 12, md: 5 }}>
          <Stack spacing={2}>
            <Section title={`Carried-over risk · ${assumptions.length}`}>
              {assumptions.length === 0
                ? <Typography variant="body2" color="text.secondary">No open assumptions.</Typography>
                : assumptions.map((a) => <Typography key={a.id} variant="body2">{a.key} · {a.title}</Typography>)}
            </Section>
            <LaterPanel title="Delivery tool">
              Sending the approved stories to a delivery tool will be added in a later phase. The baseline and package are complete without it.
            </LaterPanel>
          </Stack>
        </Grid>
      </Grid>
      {!handedOff && can('requirement.edit') && (
        <Section title="Next step">
          <RadioGroup value={next} onChange={(e) => setNext(e.target.value)} aria-label="Next step">
            <FormControlLabel value="prototype" control={<Radio />} label="Yes · UI/UX prototype first" />
            <FormControlLabel value="build" control={<Radio />} label="No · straight to build" />
          </RadioGroup>
          <TextField fullWidth size="small" label="Notes for architecture (optional)" value={notes}
            onChange={(e) => setNotes(e.target.value)} sx={{ mt: 1 }} />
          <ActionError error={action.error} />
        </Section>
      )}
      <StageFooter summary={data.handoffs[0] ? `Handed off v${data.handoffs[0].version_label}: ${data.handoffs[0].notes ?? ''}` : undefined}>
        <Button onClick={() => navigate('?tab=approve')}>Back</Button>
        {!handedOff && can('requirement.edit') && (
          <Button variant="contained" disabled={action.busy}
            onClick={() => void action.run(
              () => endpoints.handoff(req.id, `Next step: ${label}${notes.trim() ? `. ${notes.trim()}` : ''}`),
              () => { refresh(); onChanged(); },
            )}>
            Hand off package
          </Button>
        )}
      </StageFooter>
    </Stack>
  );
}

/** Stage 9 (mocks 21, 25): the locked baseline, the package checklist and the handoff. */
export function HandoffScreen(props: TabProps) {
  const [tick, setTick] = useState(0);
  const id = props.req.id;
  const state = useApi(async (): Promise<Data> => {
    const [items, decisions, trace, handoffs] = await Promise.all([
      endpoints.items(id), endpoints.decisions(id), endpoints.traceability(id), endpoints.handoffs(id),
    ]);
    return { items, decisions, trace, handoffs };
  }, `${id}|${tick}`);
  return (
    <Loadable state={state}>
      {(data) => <Screen data={data} refresh={() => setTick((t) => t + 1)} {...props} />}
    </Loadable>
  );
}
