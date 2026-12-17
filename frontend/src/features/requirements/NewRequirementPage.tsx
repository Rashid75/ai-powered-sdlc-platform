import UploadFileOutlined from '@mui/icons-material/UploadFileOutlined';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Card from '@mui/material/Card';
import CardActionArea from '@mui/material/CardActionArea';
import CardContent from '@mui/material/CardContent';
import Chip from '@mui/material/Chip';
import Divider from '@mui/material/Divider';
import Grid from '@mui/material/Grid';
import LinearProgress from '@mui/material/LinearProgress';
import MenuItem from '@mui/material/MenuItem';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import { useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router';

import { endpoints } from '../../shared/api/endpoints';
import type { Template } from '../../shared/api/types';
import { useApi } from '../../shared/api/useApi';
import { ActionError, Loadable } from '../../shared/ui/common';
import { humanize } from '../../shared/ui/format';
import { useAction } from '../../shared/ui/useAction';
import { RequireUser } from '../session/RequireUser';
import { useSession } from '../session/useSession';
import { FreeTextIntake } from './FreeTextIntake';

/** Intake methods from the mock. Free text (the default) and the form are enabled in this release. */
const METHODS = [
  { key: 'free_text', title: 'Free text', detail: 'Describe it; AI structures it', enabled: true },
  { key: 'form', title: 'Form', detail: 'Fill in fields guided by a template', enabled: true },
  { key: 'document', title: 'Upload document', detail: 'Extract from a BRD or spec', enabled: false },
  { key: 'jira', title: 'Import from Jira', detail: 'Pull existing epics or issues', enabled: false },
  { key: 'meeting', title: 'Meeting notes', detail: 'Paste a workshop summary', enabled: false },
] as const;
type Method = 'free_text' | 'form';

/** Matches the API's upload rules (documents module). */
const ACCEPT = '.pdf,.docx,.txt,.md';
const MAX_BYTES = 10 * 1024 * 1024;

interface FormState {
  title: string;
  template_id: string;
  priority: string;
  target_release: string;
  business_objective: string;
  description: string;
}

function MethodCards({ method, onChange }: { method: Method; onChange: (m: Method) => void }) {
  return (
    <Box
      role="radiogroup"
      aria-label="Intake method"
      sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', sm: 'repeat(2, 1fr)', lg: 'repeat(5, 1fr)' } }}
    >
      {METHODS.map((m) => {
        const selected = m.key === method;
        return (
          <Card
            key={m.key}
            sx={{
              borderColor: selected ? 'primary.main' : 'divider',
              borderWidth: selected ? 2 : 1,
              bgcolor: selected ? 'rgba(15, 157, 138, 0.06)' : 'background.paper',
              opacity: m.enabled ? 1 : 0.55,
            }}
          >
            <CardActionArea
              role="radio"
              aria-label={m.enabled ? m.title : `${m.title} (later phase)`}
              aria-checked={selected}
              aria-disabled={!m.enabled}
              disabled={!m.enabled}
              onClick={() => { if (m.key === 'free_text' || m.key === 'form') onChange(m.key); }}
              sx={{ height: '100%', alignItems: 'flex-start' }}
            >
              <CardContent>
                <Typography variant="h3" component="p">{m.title}</Typography>
                <Typography variant="body2" color="text.secondary">{m.detail}</Typography>
                {!m.enabled && (
                  <Typography variant="caption" color="text.secondary">Later phase</Typography>
                )}
              </CardContent>
            </CardActionArea>
          </Card>
        );
      })}
    </Box>
  );
}

function TemplateChecklist({ template, form }: { template: Template | undefined; form: FormState }) {
  // Only what the intake form itself can fill is marked done here; the rest is completed in the
  // workspace (AI analysis, questions, items) and checked again by the approval gate.
  const done = (key: string) => key === 'business_objective' && form.business_objective.trim().length > 0;
  return (
    <Card>
      <CardContent>
        <Typography variant="h3" component="h2">Template checklist</Typography>
        {!template ? (
          <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>Choose a template to see what it needs.</Typography>
        ) : (
          <>
            <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5, mb: 1.5 }}>
              {template.name} requires these sections before approval.
            </Typography>
            <Stack spacing={1.25} component="ul" sx={{ listStyle: 'none', p: 0, m: 0 }}>
              {template.mandatory_sections.map((s) => (
                <Stack key={s.key} component="li" direction="row" sx={{ alignItems: 'center', justifyContent: 'space-between' }}>
                  <Typography>{s.title}</Typography>
                  <Chip size="small" label={done(s.key) ? 'Done' : 'Missing'} color={done(s.key) ? 'success' : 'warning'} variant="outlined" />
                </Stack>
              ))}
            </Stack>
          </>
        )}
      </CardContent>
    </Card>
  );
}

function TemplateHint({ template }: { template: Template | undefined }) {
  if (!template) return null;
  // Deterministic guidance from the template, not a model call: nothing typed here is sent to an
  // AI provider before the person submits.
  const topics = template.mandatory_sections.slice(0, 4).map((s) => s.title.toLowerCase());
  return (
    <Card sx={{ bgcolor: 'rgba(103, 80, 164, 0.05)', borderColor: 'rgba(103, 80, 164, 0.25)' }}>
      <CardContent>
        <Chip size="small" label="Hint" sx={{ mb: 1.5, color: '#5B3FA8', bgcolor: 'rgba(103, 80, 164, 0.1)' }} />
        <Typography>
          This follows the <strong>{template.name}</strong> template. Expect questions on {topics.join(', ')}
          {' '}after you submit, and sign-off from {template.approval_roles.map(humanize).join(', ')}.
        </Typography>
      </CardContent>
    </Card>
  );
}

function NewRequirementForm() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const { devUser } = useSession();
  const projects = useApi(endpoints.projects, `projects|${devUser}`);
  const templates = useApi(endpoints.templates, 'templates');
  const [chosenProject, setChosenProject] = useState(params.get('project') ?? '');
  const projectList = projects.data?.items ?? [];
  const projectId = chosenProject || (projectList.length === 1 ? (projectList[0]?.id ?? '') : '');
  const perms = useApi(
    () => (projectId ? endpoints.projectPermissions(projectId) : Promise.resolve<string[]>([])),
    `${projectId}|${devUser}`,
  );
  const can = (p: string) => perms.data?.includes(p) ?? false;
  const [method, setMethod] = useState<Method>(params.get('method') === 'form' ? 'form' : 'free_text');
  const [form, setForm] = useState<FormState>({
    title: '', template_id: '', priority: 'medium', target_release: '', business_objective: '', description: '',
  });
  const [files, setFiles] = useState<File[]>([]);
  const [fileError, setFileError] = useState<string>();
  const action = useAction();
  const [phase, setPhase] = useState<string>();
  const active = (templates.data ?? []).filter((t) => t.is_active);
  const template = active.find((t) => t.id === form.template_id);
  const set = (key: keyof FormState) => (e: { target: { value: string } }) => setForm({ ...form, [key]: e.target.value });
  const valid = projectId && template && form.title.trim().length >= 3 && form.description.trim().length >= 10;

  const addFiles = (list: FileList | null) => {
    const picked = Array.from(list ?? []);
    const tooBig = picked.find((f) => f.size > MAX_BYTES);
    setFileError(tooBig ? `${tooBig.name} is larger than 10 MB` : undefined);
    setFiles([...files, ...picked.filter((f) => f.size <= MAX_BYTES)]);
  };

  const create = (analyse: boolean) => {
    if (!template) return;
    void submit({
      title: form.title.trim(),
      description: form.description.trim(),
      requirement_type: template.requirement_type,
      template_id: template.id,
      intake_channel: 'form',
      priority: form.priority,
      target_release: form.target_release.trim() || null,
      business_objective: form.business_objective.trim() || null,
    }, files, analyse);
  };

  const submit = (payload: Record<string, unknown>, files: File[], analyse: boolean) =>
    action.run(async () => {
      const req = await endpoints.createRequirement(projectId, payload);
      // The requirement exists from here on; later steps send the user to the workspace on failure
      // so nothing is lost and they can retry there.
      for (const file of files) {
        try {
          await endpoints.uploadDocument(req.id, file);
        } catch {
          void navigate(`/requirements/${req.id}?tab=documents`);
          return;
        }
      }
      if (analyse) {
        try {
          setPhase('Running AI analysis…');
          const run = await endpoints.runAgent(req.id, 'requirement_analyst');
          // Wait (up to a minute) for the run to finish so the user lands on its result. If it is
          // still going, the analysis screen keeps showing progress and polls by itself.
          for (let i = 0; i < 60 && ['queued', 'running'].includes((await endpoints.agentRun(run.id)).status); i++) {
            await new Promise((resolve) => window.setTimeout(resolve, 1000));
          }
        } catch {
          // Either way the analysis screen shows the run's state, including a failure.
        }
        void navigate(`/requirements/${req.id}?tab=analysis`);
        return;
      }
      void navigate(`/requirements/${req.id}`);
    });

  return (
    <Stack spacing={3}>
      <div>
        <Chip size="small" label="Stage 1 · Intake" sx={{ mb: 1.5, fontWeight: 600 }} />
        <Typography variant="h1">New requirement</Typography>
        <Typography color="text.secondary" sx={{ mt: 0.5 }}>
          Choose how to bring the requirement in. AI keeps a link from every extracted item back to its source.
        </Typography>
      </div>
      <MethodCards method={method} onChange={setMethod} />
      {method === 'free_text' ? (
        <Loadable state={projects}>
          {(page) => (
            <FreeTextIntake
              templates={active}
              canCreate={!perms.data || can('requirement.create')}
              needsProject={!projectId}
              canAnalyse={can('requirement.analyze')}
              busy={action.busy}
              phase={phase}
              error={<ActionError error={action.error} />}
              projectPicker={page.items.length > 1 ? (
                <TextField select fullWidth label="Project" value={chosenProject} onChange={(e) => setChosenProject(e.target.value)}>
                  {page.items.map((p) => <MenuItem key={p.id} value={p.id}>{p.key} · {p.name}</MenuItem>)}
                </TextField>
              ) : undefined}
              onCancel={() => void navigate(-1)}
              onSubmit={(d, analyse) => void submit({
                title: d.title, description: d.description, requirement_type: d.requirement_type, template_id: d.template.id,
                intake_channel: 'free_text', priority: d.priority,
              }, [], analyse)}
            />
          )}
        </Loadable>
      ) : (
      <Grid container spacing={3}>
        <Grid size={{ xs: 12, lg: 8 }}>
          <Card>
            <CardContent sx={{ p: { xs: 2, md: 4 } }}>
              <Loadable state={projects}>
                {(page) => (
                  <Grid container spacing={2.5}>
                    {page.items.length > 1 && (
                      <Grid size={12}>
                        <TextField select fullWidth label="Project" value={chosenProject}
                          onChange={(e) => setChosenProject(e.target.value)}>
                          {page.items.map((p) => <MenuItem key={p.id} value={p.id}>{p.key} · {p.name}</MenuItem>)}
                        </TextField>
                      </Grid>
                    )}
                    <Grid size={{ xs: 12, md: 6 }}>
                      <TextField fullWidth required label="Title" value={form.title} onChange={set('title')} />
                    </Grid>
                    <Grid size={{ xs: 12, md: 6 }}>
                      <TextField select fullWidth required label="Template" value={form.template_id} onChange={set('template_id')}>
                        {active.map((t) => <MenuItem key={t.id} value={t.id}>{t.name}</MenuItem>)}
                      </TextField>
                    </Grid>
                    <Grid size={{ xs: 12, md: 6 }}>
                      <TextField select fullWidth label="Priority" value={form.priority} onChange={set('priority')}>
                        {['low', 'medium', 'high', 'critical'].map((p) => <MenuItem key={p} value={p}>{humanize(p)}</MenuItem>)}
                      </TextField>
                    </Grid>
                    <Grid size={{ xs: 12, md: 6 }}>
                      <TextField fullWidth label="Target release" placeholder="e.g. Q1 2027 · Release 4.2"
                        value={form.target_release} onChange={set('target_release')} slotProps={{ htmlInput: { maxLength: 60 } }} />
                    </Grid>
                    <Grid size={12}>
                      <TextField fullWidth label="Business objective" value={form.business_objective} onChange={set('business_objective')} />
                    </Grid>
                    <Grid size={12}>
                      <TextField fullWidth required multiline minRows={4} label="Description" value={form.description}
                        onChange={set('description')} helperText="Use synthetic examples only. Never paste real customer or account data." />
                    </Grid>
                    <Grid size={12}>
                      <Box
                        component="label"
                        onDragOver={(e) => e.preventDefault()}
                        onDrop={(e) => { e.preventDefault(); addFiles(e.dataTransfer.files); }}
                        sx={{ display: 'flex', alignItems: 'center', gap: 2, p: 2.5, border: '1.5px dashed', borderColor: 'divider', borderRadius: 2, cursor: 'pointer', flexWrap: 'wrap' }}
                      >
                        <UploadFileOutlined color="action" />
                        <Box sx={{ flexGrow: 1 }}>
                          <Typography><strong>Drop supporting files or <Box component="span" sx={{ color: 'primary.main', textDecoration: 'underline' }}>browse</Box></strong></Typography>
                          <Typography variant="body2" color="text.secondary">BRD or spec: PDF, Word, text or Markdown · up to 10 MB</Typography>
                        </Box>
                        {files.map((f) => <Chip key={f.name} size="small" color="success" variant="outlined" label={`${f.name} · attached`}
                          onDelete={() => setFiles(files.filter((x) => x !== f))} />)}
                        <input hidden type="file" multiple accept={ACCEPT} aria-label="Supporting files"
                          onChange={(e) => { addFiles(e.target.files); e.target.value = ''; }} />
                      </Box>
                      {fileError && <Typography variant="body2" color="error" sx={{ mt: 0.5 }}>{fileError}</Typography>}
                    </Grid>
                  </Grid>
                )}
              </Loadable>
              {projectId && perms.data && !can('requirement.create') && (
                <Typography color="error" sx={{ mt: 2 }}>You cannot create requirements in this project.</Typography>
              )}
              <ActionError error={action.error} />
              {action.busy && phase && <LinearProgress aria-label={phase} sx={{ mt: 2 }} />}
              <Divider sx={{ my: 3 }} />
              <Stack direction="row" spacing={1.5} sx={{ justifyContent: 'flex-end', flexWrap: 'wrap' }}>
                <Button variant="outlined" color="inherit" onClick={() => void navigate(-1)}>Cancel</Button>
                <Button variant="outlined" color="inherit" disabled={!valid || !can('requirement.create') || action.busy}
                  onClick={() => void create(false)}>
                  Save draft
                </Button>
                {can('requirement.analyze') && (
                  <Button variant="contained" disabled={!valid || !can('requirement.create') || action.busy}
                    onClick={() => void create(true)}>
                    {action.busy && phase ? phase : 'Submit for AI analysis'}
                  </Button>
                )}
              </Stack>
            </CardContent>
          </Card>
        </Grid>
        <Grid size={{ xs: 12, lg: 4 }}>
          <Stack spacing={3}>
            <TemplateChecklist template={template} form={form} />
            <TemplateHint template={template} />
          </Stack>
        </Grid>
      </Grid>
      )}
    </Stack>
  );
}

export function NewRequirementPage() {
  return (
    <RequireUser>
      <NewRequirementForm />
    </RequireUser>
  );
}
