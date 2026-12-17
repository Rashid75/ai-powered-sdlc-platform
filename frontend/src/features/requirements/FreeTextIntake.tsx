import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Card from '@mui/material/Card';
import CardContent from '@mui/material/CardContent';
import Chip from '@mui/material/Chip';
import Divider from '@mui/material/Divider';
import Grid from '@mui/material/Grid';
import LinearProgress from '@mui/material/LinearProgress';
import MenuItem from '@mui/material/MenuItem';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import { type ReactNode, useRef, useState } from 'react';

import type { Template } from '../../shared/api/types';
import { humanize } from '../../shared/ui/format';
import { CHECKS, descriptionCheck, guessType, titleFrom, TYPES } from './freeTextRules';

/** Free-text intake: the person describes the requirement in their own words (rules in freeTextRules.ts). */

const PROMPTS: [string, string][] = [
  ['Who uses it', 'Who uses it: '],
  ['Approval rules', 'Approval rules: '],
  ['Limits', 'Limits: '],
  ['Why it matters', 'Why it matters: '],
  ['If something fails', 'If something fails: '],
];

export interface FreeTextSubmit {
  title: string;
  description: string;
  priority: string;
  requirement_type: string;
  template: Template;
}

interface Props {
  templates: Template[];
  canCreate: boolean;
  /** True until a project is chosen (more than one project to pick from). */
  needsProject?: boolean;
  canAnalyse: boolean;
  busy: boolean;
  phase?: string;
  error?: ReactNode;
  projectPicker?: ReactNode;
  onCancel: () => void;
  onSubmit: (data: FreeTextSubmit, analyse: boolean) => void;
}

export function FreeTextIntake({ templates, canCreate, needsProject, canAnalyse, busy, phase, error, projectPicker, onCancel, onSubmit }: Props) {
  const [title, setTitle] = useState('');
  const [priority, setPriority] = useState('medium');
  const [text, setText] = useState('');
  const [chosenType, setChosenType] = useState('');
  const [picking, setPicking] = useState(false);
  const box = useRef<HTMLTextAreaElement>(null);
  const checks = descriptionCheck(text);
  const found = checks.filter((c) => c.found).length;
  const type = chosenType || guessType(text);
  const template = templates.find((t) => t.requirement_type === type);
  const ready = text.trim().length >= 10 && Boolean(template) && canCreate && !needsProject && !busy;

  const addPrompt = (prompt: string) => {
    const next = text.trim() ? `${text.replace(/\s+$/, '')}\n${prompt}` : prompt;
    setText(next);
    window.setTimeout(() => {
      box.current?.focus();
      box.current?.setSelectionRange(next.length, next.length);
    }, 0);
  };
  const submit = (analyse: boolean) => {
    if (!template) return;
    onSubmit({ title: titleFrom(title, text), description: text.trim(), priority, requirement_type: type, template }, analyse);
  };

  return (
    <Grid container spacing={3}>
      <Grid size={{ xs: 12, lg: 8 }}>
        <Card>
          <CardContent sx={{ p: { xs: 2, md: 4 } }}>
            <Stack spacing={2.5}>
              <Alert severity="warning">
                Prototype: use dummy data only. Don’t enter customer, account or confidential company information.
              </Alert>
              {projectPicker}
              <Grid container spacing={2.5}>
                <Grid size={{ xs: 12, md: 8 }}>
                  <TextField fullWidth label="Title (optional)" value={title} onChange={(e) => setTitle(e.target.value)}
                    slotProps={{ htmlInput: { maxLength: 200 } }}
                    helperText={title.trim() ? undefined : 'Left empty, the first sentence becomes the title.'} />
                </Grid>
                <Grid size={{ xs: 12, md: 4 }}>
                  <TextField select fullWidth label="Priority" value={priority} onChange={(e) => setPriority(e.target.value)}>
                    {['low', 'medium', 'high', 'critical'].map((p) => <MenuItem key={p} value={p}>{humanize(p)}</MenuItem>)}
                  </TextField>
                </Grid>
              </Grid>
              <div>
                <Stack direction="row" sx={{ justifyContent: 'space-between', mb: 0.75 }}>
                  <Typography component="label" htmlFor="free-text" sx={{ fontWeight: 600 }}>
                    Describe the requirement in your own words
                  </Typography>
                  <Typography variant="body2" color="text.secondary">{text.length} characters</Typography>
                </Stack>
                <TextField id="free-text" fullWidth multiline minRows={8} value={text} inputRef={box}
                  onChange={(e) => setText(e.target.value)} slotProps={{ htmlInput: { maxLength: 20000 } }}
                  placeholder="e.g. Corporate users should be able to set up standing orders so recurring supplier payments go out automatically every month." />
                <Typography variant="body2" color="text.secondary" sx={{ mt: 0.75 }}>
                  Tip: say who needs it, what they need to do, why, and any rules or limits. Don’t worry about format — AI structures it.
                </Typography>
              </div>
              <div>
                <Typography sx={{ fontWeight: 600, mb: 1 }}>Add more detail</Typography>
                <Stack direction="row" sx={{ flexWrap: 'wrap', gap: 1 }}>
                  {PROMPTS.map(([label, prompt]) => (
                    <Chip key={label} label={`+ ${label}`} variant="outlined" onClick={() => addPrompt(prompt)} />
                  ))}
                </Stack>
              </div>
              {picking ? (
                <TextField select label="Requirement type" value={type} onChange={(e) => { setChosenType(e.target.value); setPicking(false); }}
                  helperText={template ? `Uses the ${template.name} template.` : 'No active template for this type. Choose another type.'}
                  error={!template}>
                  {TYPES.map(([k, label]) => <MenuItem key={k} value={k}>{label}</MenuItem>)}
                </TextField>
              ) : text.trim().length >= 10 && (
                <Stack direction="row" spacing={1} sx={{ alignItems: 'center', flexWrap: 'wrap' }} aria-label="Suggested type">
                  <Typography variant="body2" color="text.secondary">
                    {chosenType ? 'Type' : 'Looks like'}: <strong>{TYPES.find(([k]) => k === type)?.[1]}</strong>
                    {template ? ` · ${template.name} template` : ' · no active template for this type'}
                  </Typography>
                  <Button size="small" onClick={() => setPicking(true)}>Change</Button>
                </Stack>
              )}
              {needsProject ? <Typography color="text.secondary">Choose a project to save the requirement.</Typography>
                : !canCreate && <Typography color="error">You cannot create requirements in this project.</Typography>}
              {error}
              {busy && phase && <LinearProgress aria-label={phase} />}
            </Stack>
            <Divider sx={{ my: 3 }} />
            <Stack direction="row" spacing={1.5} sx={{ justifyContent: 'flex-end', flexWrap: 'wrap' }}>
              <Button variant="outlined" color="inherit" onClick={onCancel}>Cancel</Button>
              <Button variant="outlined" color="inherit" disabled={!ready} onClick={() => submit(false)}>Save draft</Button>
              {canAnalyse && (
                <Button variant="contained" disabled={!ready} onClick={() => submit(true)}>
                  {busy && phase ? phase : 'Analyse with AI'}
                </Button>
              )}
            </Stack>
          </CardContent>
        </Card>
      </Grid>
      <Grid size={{ xs: 12, lg: 4 }}>
        <Stack spacing={3}>
          <Card>
            <CardContent>
              <Typography variant="h3" component="h2">Description check</Typography>
              <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5, mb: 1.5 }}>
                Updates as you type. Anything missing becomes a question from AI.
              </Typography>
              <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', mb: 2 }}>
                <LinearProgress variant="determinate" value={(found / CHECKS.length) * 100} aria-label="Description check progress"
                  sx={{ flexGrow: 1, height: 6, borderRadius: 3 }} />
                <Typography variant="body2">{found} of {CHECKS.length} found</Typography>
              </Stack>
              <Stack spacing={1.5} component="ul" aria-label="Description check" sx={{ listStyle: 'none', p: 0, m: 0 }}>
                {checks.map((c) => (
                  <Stack key={c.key} component="li" direction="row" sx={{ alignItems: 'center', justifyContent: 'space-between', gap: 1 }}>
                    <div>
                      <Typography sx={{ fontWeight: 500 }}>{c.title}</Typography>
                      <Typography variant="caption" color="text.secondary">{c.detail}</Typography>
                    </div>
                    <Chip size="small" label={c.found ? 'Found' : 'AI will ask'} color={c.found ? 'success' : 'warning'} variant="outlined" />
                  </Stack>
                ))}
              </Stack>
            </CardContent>
          </Card>
          <Card sx={{ bgcolor: 'rgba(103, 80, 164, 0.05)', borderColor: 'rgba(103, 80, 164, 0.25)' }}>
            <CardContent>
              <Chip size="small" label="What AI does next" sx={{ mb: 1.5, color: '#5B3FA8', bgcolor: 'rgba(103, 80, 164, 0.1)' }} />
              <Stack spacing={1.5} component="ol" sx={{ listStyle: 'none', p: 0, m: 0 }}>
                {[
                  'Reads your description and confirms the type and template',
                  'Flags gaps, ambiguities and assumptions',
                  'Asks you clarifying questions; you answer in the app',
                  'Produces a well-formed requirement: user stories, acceptance criteria and business rules',
                ].map((step, i) => (
                  <Stack key={step} component="li" direction="row" spacing={1.5}>
                    <Box sx={{ flex: '0 0 24px', height: 24, borderRadius: '50%', bgcolor: '#5B3FA8', color: '#fff', display: 'grid', placeItems: 'center', fontSize: 12, fontWeight: 600 }}>
                      {i + 1}
                    </Box>
                    <Typography variant="body2">{step}</Typography>
                  </Stack>
                ))}
              </Stack>
              <Divider sx={{ my: 2 }} />
              <Typography variant="body2" color="text.secondary">
                You review every suggestion. Nothing is confirmed without a person’s approval.
              </Typography>
            </CardContent>
          </Card>
        </Stack>
      </Grid>
    </Grid>
  );
}
