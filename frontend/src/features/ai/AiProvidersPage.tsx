import CheckCircleOutlined from '@mui/icons-material/CheckCircleOutlined';
import ErrorOutlineOutlined from '@mui/icons-material/ErrorOutlineOutlined';
import Alert from '@mui/material/Alert';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Card from '@mui/material/Card';
import Checkbox from '@mui/material/Checkbox';
import Chip from '@mui/material/Chip';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import FormControlLabel from '@mui/material/FormControlLabel';
import LinearProgress from '@mui/material/LinearProgress';
import List from '@mui/material/List';
import ListItem from '@mui/material/ListItem';
import MenuItem from '@mui/material/MenuItem';
import Stack from '@mui/material/Stack';
import Switch from '@mui/material/Switch';
import Tab from '@mui/material/Tab';
import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableContainer from '@mui/material/TableContainer';
import TableHead from '@mui/material/TableHead';
import TableRow from '@mui/material/TableRow';
import Tabs from '@mui/material/Tabs';
import TextField from '@mui/material/TextField';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import { useState, type ReactNode } from 'react';
import { useSearchParams } from 'react-router';

import { endpoints } from '../../shared/api/endpoints';
import { ApiError } from '../../shared/api/errors';
import type { AIChangeRequest, AIModel, AIProvider, AITask, AIUsageRow } from '../../shared/api/types';
import { useApi } from '../../shared/api/useApi';
import { ActionError, Empty, Loadable, PanelHeader, StatusChip } from '../../shared/ui/common';
import { timeAgo } from '../../shared/ui/dates';
import { humanize } from '../../shared/ui/format';
import { useAction } from '../../shared/ui/useAction';
import { RequireUser } from '../session/RequireUser';
import { useSession } from '../session/useSession';

const muted = { color: 'text.secondary' } as const;

const KINDS: [AIProvider['kind'], string][] = [
  ['gemini', 'Google Gemini'],
  ['anthropic', 'Anthropic Claude'],
  ['openai', 'OpenAI'],
  ['openai_compatible', 'In-region gateway (chat-completions API)'],
];
const LEVELS = ['internal', 'confidential', 'restricted'] as const;
/** The key's usual name, so nobody has to invent one. */
const SECRET: Partial<Record<AIProvider['kind'], string>> = { gemini: 'AI_GEMINI', anthropic: 'AI_CLAUDE', openai: 'AI_OPENAI' };
const HOST: Partial<Record<AIProvider['kind'], string>> = {
  gemini: 'generativelanguage.googleapis.com', anthropic: 'api.anthropic.com', openai: 'api.openai.com',
};
/** Lines the first and last column up with the card's title bar. */
const edge = { '& th:first-of-type, & td:first-of-type': { pl: 2.5 }, '& th:last-of-type, & td:last-of-type': { pr: 2.5 } } as const;

const kindLabel = (kind: string) => KINDS.find(([k]) => k === kind)?.[1] ?? humanize(kind);

/** 409: tasks still use it, and the administrator may switch it off anyway. */
const tasksInUse = (error: unknown): string[] | null => {
  if (!(error instanceof ApiError) || error.status !== 409) return null;
  const d = error.details as { tasks?: string[]; can_confirm?: boolean } | null;
  return d?.can_confirm && d.tasks ? d.tasks : null;
};

/** A change that waits for a second administrator comes back as a change request (HTTP 202). */
const isRequest = (r: unknown): r is AIChangeRequest =>
  typeof r === 'object' && r !== null && 'summary' in r && 'action' in r && 'status' in r;
/** Wraps a mutation so a "waiting for approval" answer is shown to the user. */
type Submit = (fn: () => Promise<unknown>) => () => Promise<void>;

// ---------------------------------------------------------------- providers

type ProviderForm = {
  name: string; kind: AIProvider['kind']; base_url: string; secret_ref: string; data_residency: string;
  max_classification: AIProvider['max_classification']; classification_justification: string;
  inference_geo: string; notes: string;
};

function ProviderDialog({ provider, onClose, onSaved }: { provider?: AIProvider; onClose: () => void; onSaved: () => void }) {
  const guarded = (f: ProviderForm) => [f.base_url, f.secret_ref, f.max_classification].join('|');
  const [f, setF] = useState<ProviderForm>({
    name: provider?.name ?? '',
    kind: provider?.kind ?? 'gemini',
    base_url: provider?.base_url ?? '',
    secret_ref: provider?.secret_ref ?? 'AI_GEMINI',
    data_residency: provider?.data_residency ?? '',
    max_classification: provider?.max_classification ?? 'internal',
    classification_justification: provider?.classification_justification ?? '',
    inference_geo: provider?.inference_geo ?? '',
    notes: provider?.notes ?? '',
  });
  const action = useAction();
  const set = (k: keyof ProviderForm) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const needsReason = f.max_classification !== 'internal';
  const body = {
    name: f.name,
    base_url: f.kind === 'openai_compatible' ? f.base_url || null : null,
    secret_ref: f.secret_ref || null,
    data_residency: f.data_residency,
    max_classification: f.max_classification,
    classification_justification: f.classification_justification || null,
    inference_geo: f.kind === 'anthropic' ? f.inference_geo || null : null,
    notes: f.notes || null,
  };
  const refOk = /^AI_[A-Z0-9_]{1,36}$/.test(f.secret_ref);
  const urlOk = f.kind !== 'openai_compatible' || /^https:\/\/[^/@:?#\s]+(\/[^?#\s]*)?$/.test(f.base_url);
  const ready = f.name.trim().length >= 2 && f.data_residency.trim().length >= 2 && refOk && urlOk
    && (!needsReason || f.classification_justification.trim());
  const save = () => action.run(
    () => (provider ? endpoints.updateAiProvider(provider.id, body) : endpoints.createAiProvider({ ...body, kind: f.kind, is_enabled: false })),
    onSaved,
  );
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="sm">
      <DialogTitle>{provider ? `Edit ${provider.name}` : 'Add AI provider'}</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ mt: 1 }}>
          <TextField label="Name" value={f.name} onChange={set('name')} placeholder="e.g. Claude via KSA gateway" />
          <TextField select label="Type" value={f.kind} disabled={Boolean(provider)}
            onChange={(e) => {
              const kind = e.target.value as AIProvider['kind'];
              // Follow the type until someone types a name of their own.
              const own = f.secret_ref !== (SECRET[f.kind] ?? '');
              setF({ ...f, kind, secret_ref: own ? f.secret_ref : SECRET[kind] ?? '' });
            }}>
            {KINDS.map(([k, label]) => <MenuItem key={k} value={k}>{label}</MenuItem>)}
          </TextField>
          {f.kind === 'openai_compatible' && (
            <TextField label="Gateway URL" value={f.base_url} onChange={set('base_url')} placeholder="https://ai-gateway.example.internal/v1"
              error={Boolean(f.base_url) && !urlOk}
              helperText={`https on the standard port, no user name or password in the address. The server sends the key only to hosts listed in APP_SECRET_HOSTS_${f.secret_ref || 'AI_<NAME>'}. Prefer a gateway hosted in KSA, UAE or Bahrain.`} />
          )}
          <TextField label="Secret name" value={f.secret_ref}
            onChange={(e) => setF({ ...f, secret_ref: e.target.value.toUpperCase().replace(/[^A-Z0-9_]/g, '_') })}
            error={Boolean(f.secret_ref) && !refOk}
            helperText={`Starts with AI_. The API key is never entered here: the server reads it from APP_SECRET_${f.secret_ref || 'AI_<NAME>'}, filled by your secrets manager.`} />
          {HOST[f.kind] && (
            <Alert severity="info">Calls always go to {HOST[f.kind]}. Allow that host in APP_SECRET_HOSTS_{f.secret_ref || 'AI_<NAME>'}.</Alert>
          )}
          {f.kind === 'anthropic' && (
            <TextField label="Inference region (optional)" value={f.inference_geo} onChange={set('inference_geo')}
              helperText="Only where the provider offers it; confirm residency in the contract, not here." />
          )}
          <TextField label="Where data is processed" value={f.data_residency} onChange={set('data_residency')}
            placeholder="e.g. KSA (Riyadh), provider-hosted US" />
          <TextField select label="Highest data level it may receive" value={f.max_classification} onChange={set('max_classification')}
            helperText="Projects above this level are refused for this provider.">
            {LEVELS.map((l) => <MenuItem key={l} value={l}>{humanize(l)}</MenuItem>)}
          </TextField>
          {needsReason && (
            <TextField label="Approval reference" value={f.classification_justification} onChange={set('classification_justification')}
              multiline minRows={2} required
              helperText="Required above Internal: DPIA, data-residency or cross-border approval reference." />
          )}
          <TextField label="Notes (optional)" value={f.notes} onChange={set('notes')} />
          {!provider && (
            <Alert severity="info">The provider is added switched off. Switching it on needs a second administrator’s approval.</Alert>
          )}
          {provider?.is_enabled && guarded(f) !== guarded({ ...f, base_url: provider.base_url ?? '', secret_ref: provider.secret_ref ?? '', max_classification: provider.max_classification }) && (
            <Alert severity="warning">Changing the address, secret or data level switches this provider off until a second administrator approves it again.</Alert>
          )}
          <ActionError error={action.error} />
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button variant="contained" disabled={!ready || action.busy} onClick={() => void save()}>{provider ? 'Save' : 'Add'}</Button>
      </DialogActions>
    </Dialog>
  );
}

/** One setting of a provider; `ok` false marks what still stops it from working. */
function Setting({ label, ok, children }: { label: string; ok?: boolean; children: ReactNode }) {
  return (
    <div>
      <Typography component="dt" variant="body2" sx={muted}>{label}</Typography>
      <Typography component="dd" variant="body2" sx={{ m: 0, display: 'flex', gap: 0.75, alignItems: 'flex-start', overflowWrap: 'anywhere' }}>
        {ok !== undefined && (ok
          ? <CheckCircleOutlined aria-hidden color="success" sx={{ fontSize: 18, mt: 0.25 }} />
          : <ErrorOutlineOutlined aria-hidden color="warning" sx={{ fontSize: 18, mt: 0.25 }} />)}
        <span>{children}</span>
      </Typography>
    </div>
  );
}

/** Asks before deleting; the API refuses anything still in use and records the deletion. */
function ConfirmDelete({ title, children, onClose, onConfirm }: {
  title: string; children: ReactNode; onClose: () => void; onConfirm: () => Promise<unknown>;
}) {
  const action = useAction();
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="xs">
      <DialogTitle>{title}</DialogTitle>
      <DialogContent>
        <Typography variant="body2" component="div">{children}</Typography>
        <Typography variant="body2" sx={{ ...muted, mt: 1.5 }}>
          This cannot be undone. Past usage records and the audit trail are kept.
        </Typography>
        <ActionError error={action.error} />
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button color="error" variant="contained" disabled={action.busy} onClick={() => void action.run(onConfirm, onClose)}>
          Delete
        </Button>
      </DialogActions>
    </Dialog>
  );
}

/** Tasks that use any of the given models, as their model or fallback. */
const tasksOn = (tasks: AITask[], modelIds: string[]) =>
  tasks.filter((t) => [t.model_pk, t.fallback_model_pk].some((id) => id && modelIds.includes(id))).map((t) => t.name);
const usedBy = (tasks: AITask[], modelIds: string[]) => {
  const names = tasksOn(tasks, modelIds);
  return names.length ? `Used by ${names.join(', ')}. Choose another model there first.` : null;
};

/** On/off for a provider or model. Switching off something tasks use asks first. */
function PowerSwitch({ name, on, save, onDone, showState = false }: {
  name: string; on: boolean; save: (body: { is_enabled: boolean; confirm_in_use?: boolean }) => Promise<unknown>;
  onDone: () => void; showState?: boolean;
}) {
  const action = useAction();
  const [inUse, setInUse] = useState<string[] | null>(null);
  const toggle = (is_enabled: boolean) => action.run(async () => {
    try {
      await save({ is_enabled });
      onDone();
    } catch (err) {
      const tasks = tasksInUse(err);
      if (!tasks) throw err;
      setInUse(tasks);
    }
  });
  const input = (
    <Switch checked={on} disabled={action.busy} slotProps={{ input: { 'aria-label': `Enable ${name}` } }}
      onChange={(e) => void toggle(e.target.checked)} />
  );
  return (
    <>
      {showState
        ? <FormControlLabel label={on ? 'On' : 'Off'} sx={{ m: 0, '& .MuiFormControlLabel-label': { minWidth: 24, fontSize: 14 } }} control={input} />
        : input}
      {!inUse && <ActionError error={action.error} />}
      {inUse && (
        <Dialog open onClose={() => setInUse(null)} fullWidth maxWidth="xs">
          <DialogTitle>Switch off {name}?</DialogTitle>
          <DialogContent>
            <Typography variant="body2">
              {inUse.join(', ')} {inUse.length === 1 ? 'uses' : 'use'} it. Without another model or a fallback there, that AI work
              stops with an error until you choose one.
            </Typography>
            <ActionError error={action.error} />
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setInUse(null)}>Keep it on</Button>
            <Button color="error" variant="contained" disabled={action.busy}
              onClick={() => void action.run(() => save({ is_enabled: false, confirm_in_use: true }), () => { setInUse(null); onDone(); })}>
              Switch off
            </Button>
          </DialogActions>
        </Dialog>
      )}
    </>
  );
}

function DeleteButton({ label, blockedBy, onClick }: { label: string; blockedBy: string | null; onClick: () => void }) {
  const button = (
    <Button size="small" color="error" disabled={blockedBy !== null} onClick={onClick} aria-label={label}>Delete</Button>
  );
  return blockedBy ? <Tooltip title={blockedBy}><span>{button}</span></Tooltip> : button;
}

function Providers({ providers, models, tasks, pending, refresh, submit }: {
  providers: AIProvider[]; models: AIModel[]; tasks: AITask[]; pending: AIChangeRequest[]; refresh: () => void; submit: Submit;
}) {
  const [editing, setEditing] = useState<AIProvider | 'new' | null>(null);
  const [deleting, setDeleting] = useState<AIProvider | null>(null);
  const action = useAction();
  const modelsOf = (id: string) => models.filter((m) => m.provider_id === id);
  const blocked = (p: AIProvider) => usedBy(tasks, modelsOf(p.id).map((m) => m.id));
  return (
    <Card>
      <PanelHeader title="Providers" count={String(providers.length)}
        action={<Button size="small" variant="outlined" onClick={() => setEditing('new')}>+ Add provider</Button>} />
      <ActionError error={action.error} />
      {providers.length === 0 && (
        <Box sx={{ px: 2.5, py: 2 }}><Empty>No providers yet. Add Gemini, Claude or OpenAI to use AI in the platform.</Empty></Box>
      )}
      <List disablePadding aria-label="Providers">
        {providers.map((p, i) => (
          <ListItem key={p.id} divider={i < providers.length - 1} sx={{ display: 'block', px: 2.5, py: 2 }}>
            <Stack direction="row" sx={{ alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
              <Box sx={{ flexGrow: 1 }}>
                <Typography sx={{ fontWeight: 600 }}>{p.name}</Typography>
                <Typography variant="body2" sx={muted}>{kindLabel(p.kind)}</Typography>
              </Box>
              {pending.some((c) => c.target_id === p.id) && <Chip size="small" color="warning" variant="outlined" label="Pending approval" />}
              <Button size="small" disabled={action.busy} aria-label={`Test connection to ${p.name}`}
                onClick={() => void action.run(() => endpoints.testAiProvider(p.id), refresh)}>Test connection</Button>
              <Button size="small" aria-label={`Edit ${p.name}`} onClick={() => setEditing(p)}>Edit</Button>
              <DeleteButton label={`Delete ${p.name}`} blockedBy={blocked(p)} onClick={() => setDeleting(p)} />
              <PowerSwitch name={p.name} on={p.is_enabled} showState onDone={refresh}
                save={(body) => submit(() => endpoints.updateAiProvider(p.id, body))()} />
            </Stack>
            <Box component="dl" sx={{ m: 0, mt: 1.5, display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr', lg: 'repeat(5, 1fr)' } }}>
              <Setting label="Data processed in">{p.data_residency}</Setting>
              <Setting label="Highest data level">{humanize(p.max_classification)}</Setting>
              <Setting label="API key" ok={p.secret_configured}>
                {`APP_SECRET_${p.secret_ref ?? ''} ${p.secret_configured ? 'set' : 'missing'}`}
              </Setting>
              <Setting label="Key may be sent to" ok={p.host_allowed}>
                {p.host_allowed ? `${p.target_host ?? ''} allowed` : `${p.target_host ?? 'address'} not allowed`}
                {!p.host_allowed && (
                  <Typography component="span" variant="body2" sx={{ ...muted, display: 'block' }}>
                    Server allows: {p.allowed_hosts.length ? p.allowed_hosts.join(', ') : 'no hosts'}
                  </Typography>
                )}
              </Setting>
              <Setting label="Connection" ok={p.test_ok ?? undefined}>
                {p.tested_at ? `${p.test_ok ? 'Working' : 'Failed'}, tested ${timeAgo(p.tested_at)}` : 'Not tested yet'}
                {p.test_message && <Typography component="span" variant="body2" sx={{ ...muted, display: 'block' }}>{p.test_message}</Typography>}
              </Setting>
            </Box>
          </ListItem>
        ))}
      </List>
      {editing && (
        <ProviderDialog provider={editing === 'new' ? undefined : editing} onClose={() => setEditing(null)}
          onSaved={() => { setEditing(null); refresh(); }} />
      )}
      {deleting && (
        <ConfirmDelete title={`Delete ${deleting.name}?`} onClose={() => { setDeleting(null); refresh(); }}
          onConfirm={() => endpoints.deleteAiProvider(deleting.id)}>
          {modelsOf(deleting.id).length
            ? <>Its {modelsOf(deleting.id).length} model(s) are deleted too: {modelsOf(deleting.id).map((m) => m.display_name).join(', ')}. Pending approvals for it are cancelled.</>
            : <>Pending approvals for it are cancelled.</>}
        </ConfirmDelete>
      )}
    </Card>
  );
}

// ---------------------------------------------------------------- models

const EFFORTS = ['low', 'medium', 'high', 'xhigh', 'max'];
const text = (v: string | number | null | undefined) => (v === null || v === undefined ? '' : String(v));
const numberOrNull = (v: string) => (v.trim() === '' ? null : Number(v));
/** An empty field is fine (not known, or the default); anything else must be a number in range. */
const inRange = (v: string, min: number, max = Infinity) => v.trim() === '' || (Number(v) >= min && Number(v) <= max);

function ModelDialog({ model, providers, onClose, onSaved, submit }: {
  model?: AIModel; providers: AIProvider[]; onClose: () => void; onSaved: () => void; submit: Submit;
}) {
  const [f, setF] = useState({
    provider_id: model?.provider_id ?? providers[0]?.id ?? '', model_id: model?.model_id ?? '', display_name: model?.display_name ?? '',
    effort: model?.effort ?? '', max_output_tokens: text(model?.max_output_tokens ?? 16000), max_input_tokens: text(model?.max_input_tokens),
    input_cost_per_mtok: text(model?.input_cost_per_mtok && Number(model.input_cost_per_mtok)),
    output_cost_per_mtok: text(model?.output_cost_per_mtok && Number(model.output_cost_per_mtok)),
    structured_output: model?.capabilities.includes('structured_output') ?? true,
    temperature: model?.capabilities.includes('temperature') ?? false,
    allow_refusal_fallback: model?.allow_refusal_fallback ?? false,
  });
  const action = useAction();
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const provider = providers.find((p) => p.id === f.provider_id);
  const claude = provider?.kind === 'anthropic';
  const ready = f.provider_id && f.model_id.trim().length >= 2 && f.display_name.trim().length >= 2
    && f.max_output_tokens.trim() !== '' && inRange(f.max_output_tokens, 256, 64000) && inRange(f.max_input_tokens, 256)
    && inRange(f.input_cost_per_mtok, 0) && inRange(f.output_cost_per_mtok, 0);
  const body = {
    display_name: f.display_name.trim(), effort: f.effort || null, max_output_tokens: Number(f.max_output_tokens),
    max_input_tokens: numberOrNull(f.max_input_tokens),
    input_cost_per_mtok: numberOrNull(f.input_cost_per_mtok), output_cost_per_mtok: numberOrNull(f.output_cost_per_mtok),
    capabilities: [...(f.structured_output ? ['structured_output'] : []), ...(f.temperature && !claude ? ['temperature'] : [])],
    allow_refusal_fallback: f.allow_refusal_fallback,
  };
  const save = () => action.run(submit(() => (model
    ? endpoints.updateAiModel(model.id, body)
    : endpoints.createAiModel({ ...body, provider_id: f.provider_id, model_id: f.model_id.trim() }))), onSaved);
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="sm">
      <DialogTitle>{model ? `Edit ${model.display_name}` : 'Add model'}</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ mt: 1 }}>
          <TextField select label="Provider" value={f.provider_id} onChange={set('provider_id')} disabled={Boolean(model)}
            helperText={providers.length === 0 ? 'Add a provider first.' : undefined}>
            {providers.map((p) => <MenuItem key={p.id} value={p.id}>{p.name}</MenuItem>)}
          </TextField>
          <TextField label="Model ID" value={f.model_id} onChange={set('model_id')} disabled={Boolean(model)}
            helperText={model ? 'To use another model ID, add a new model.' : 'Exactly as the provider writes it.'} />
          <TextField label="Display name" value={f.display_name} onChange={set('display_name')} />
          <TextField select label="Effort (optional)" value={f.effort} onChange={set('effort')}>
            <MenuItem value="">Provider default</MenuItem>
            {EFFORTS.map((e) => <MenuItem key={e} value={e}>{humanize(e)}</MenuItem>)}
          </TextField>
          <Stack direction="row" spacing={2}>
            <TextField fullWidth label="Max input tokens (optional)" type="number" value={f.max_input_tokens} onChange={set('max_input_tokens')} />
            <TextField fullWidth label="Max output tokens" type="number" value={f.max_output_tokens} onChange={set('max_output_tokens')} />
          </Stack>
          <Stack direction="row" spacing={2}>
            <TextField fullWidth label="Input USD / M tokens" type="number" value={f.input_cost_per_mtok} onChange={set('input_cost_per_mtok')} />
            <TextField fullWidth label="Output USD / M tokens" type="number" value={f.output_cost_per_mtok} onChange={set('output_cost_per_mtok')} />
          </Stack>
          <Typography variant="caption" sx={muted}>Leave the prices empty if you do not know them: costs are then shown as “price not set”.</Typography>
          <div>
            <FormControlLabel label="Can answer in a fixed JSON structure (every AI task needs this)"
              control={<Checkbox checked={f.structured_output} onChange={(e) => setF({ ...f, structured_output: e.target.checked })} />} />
            <FormControlLabel label={claude ? 'Accepts a temperature (Claude models do not)' : 'Accepts a temperature'}
              control={<Checkbox checked={f.temperature && !claude} disabled={claude} onChange={(e) => setF({ ...f, temperature: e.target.checked })} />} />
            <FormControlLabel label="Allow the provider to retry a declined request on another of its models"
              control={<Checkbox checked={f.allow_refusal_fallback} onChange={(e) => setF({ ...f, allow_refusal_fallback: e.target.checked })} />} />
          </div>
          <Typography variant="caption" sx={muted}>
            The last one is off by default: it is one more model processing your data, so a second administrator must approve it.
          </Typography>
          <ActionError error={action.error} />
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button variant="contained" disabled={!ready || action.busy} onClick={() => void save()}>{model ? 'Save' : 'Add'}</Button>
      </DialogActions>
    </Dialog>
  );
}

const price = (m: AIModel) => (m.input_cost_per_mtok === null || m.output_cost_per_mtok === null
  ? 'Not set' : `${Number(m.input_cost_per_mtok)} / ${Number(m.output_cost_per_mtok)}`);

function Models({ providers, models, tasks, refresh, submit }: {
  providers: AIProvider[]; models: AIModel[]; tasks: AITask[]; refresh: () => void; submit: Submit;
}) {
  const [editing, setEditing] = useState<AIModel | 'new' | null>(null);
  const [deleting, setDeleting] = useState<AIModel | null>(null);
  const name = (id: string) => providers.find((p) => p.id === id)?.name ?? '—';
  return (
    <Card>
      <PanelHeader title="Models" count={String(models.length)}
        action={<Button size="small" variant="outlined" onClick={() => setEditing('new')}>+ Add model</Button>} />
      <TableContainer>
        <Table size="small" aria-label="Models" sx={edge}>
          <TableHead>
            <TableRow>
              <TableCell>Model</TableCell><TableCell>Effort</TableCell>
              <TableCell align="right">Max tokens<br />in / out</TableCell>
              <TableCell align="right">USD per M<br />in / out</TableCell><TableCell align="right">Enabled</TableCell><TableCell />
            </TableRow>
          </TableHead>
          <TableBody>
            {models.map((m) => (
              <TableRow key={m.id}>
                <TableCell>
                  <Typography variant="body2" sx={{ fontWeight: 600 }}>{m.display_name}</Typography>
                  <Typography variant="body2" sx={muted}>
                    {name(m.provider_id)}{m.model_id !== m.display_name && ` · ${m.model_id}`}
                  </Typography>
                </TableCell>
                <TableCell>{m.effort ? humanize(m.effort) : 'Default'}</TableCell>
                <TableCell align="right">{m.max_input_tokens?.toLocaleString() ?? '—'} / {m.max_output_tokens.toLocaleString()}</TableCell>
                <TableCell align="right">{price(m)}</TableCell>
                <TableCell align="right">
                  <PowerSwitch name={m.display_name} on={m.is_enabled} onDone={refresh}
                    save={(body) => submit(() => endpoints.updateAiModel(m.id, body))()} />
                </TableCell>
                <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}>
                  <Button size="small" aria-label={`Edit ${m.display_name}`} onClick={() => setEditing(m)}>Edit</Button>
                  <DeleteButton label={`Delete ${m.display_name}`} blockedBy={usedBy(tasks, [m.id])} onClick={() => setDeleting(m)} />
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </TableContainer>
      {models.length === 0 && <Box sx={{ px: 2.5, py: 2 }}><Empty>No models yet.</Empty></Box>}
      {editing && (
        <ModelDialog model={editing === 'new' ? undefined : editing} providers={providers} submit={submit} onClose={() => setEditing(null)}
          onSaved={() => { setEditing(null); refresh(); }} />
      )}
      {deleting && (
        <ConfirmDelete title={`Delete ${deleting.display_name}?`} onClose={() => { setDeleting(null); refresh(); }}
          onConfirm={() => endpoints.deleteAiModel(deleting.id)}>
          Model <strong>{deleting.model_id}</strong> on {name(deleting.provider_id)} is removed. Pending approvals for it are cancelled.
        </ConfirmDelete>
      )}
    </Card>
  );
}

// ---------------------------------------------------------------- tasks

function TaskDialog({ task, providers, models, onClose, onSaved }: {
  task: AITask; providers: AIProvider[]; models: AIModel[]; onClose: () => void; onSaved: (pending: AIChangeRequest[]) => void;
}) {
  const [f, setF] = useState({
    model_pk: task.model_pk ?? '', fallback_model_pk: task.fallback_model_pk ?? '', temperature: text(task.temperature && Number(task.temperature)),
    max_output_tokens: text(task.max_output_tokens), timeout_seconds: text(task.timeout_seconds), retry_count: text(task.retry_count),
    is_active: task.is_active,
  });
  const action = useAction();
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const providerOf = (id: string) => providers.find((p) => p.id === models.find((m) => m.id === id)?.provider_id);
  const isOn = (m: AIModel) => m.is_enabled && Boolean(providerOf(m.id)?.is_enabled);
  // What can take the task, plus what it has now even if that was switched off since.
  const options = (current: string | null) => models.filter((m) => (isOn(m) && m.capabilities.includes('structured_output')) || m.id === current);
  const option = (m: AIModel) => (
    <MenuItem key={m.id} value={m.id}>{providerOf(m.id)?.name} · {m.display_name}{isOn(m) ? '' : ' (switched off)'}</MenuItem>
  );
  const main = providerOf(f.model_pk);
  const fallback = providerOf(f.fallback_model_pk);
  const without = [f.model_pk, f.fallback_model_pk]
    .flatMap((id) => models.filter((m) => m.id === id && !m.capabilities.includes('temperature'))).map((m) => m.display_name);
  const asks = (f.model_pk !== '' && f.model_pk !== task.model_pk) || (f.fallback_model_pk !== '' && f.fallback_model_pk !== task.fallback_model_pk);
  const ready = inRange(f.temperature, 0, 2) && inRange(f.max_output_tokens, 256, 64000)
    && f.timeout_seconds.trim() !== '' && inRange(f.timeout_seconds, 5, 120) && f.retry_count.trim() !== '' && inRange(f.retry_count, 0, 3);
  const save = () => action.run(async () => {
    const saved = await endpoints.setAiTask(task.key, {
      model_pk: f.model_pk || null, fallback_model_pk: f.fallback_model_pk || null, temperature: f.temperature.trim() || null,
      max_output_tokens: numberOrNull(f.max_output_tokens), timeout_seconds: Number(f.timeout_seconds),
      retry_count: Number(f.retry_count), is_active: f.is_active,
    });
    onSaved(saved.pending);
  });
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="sm">
      <DialogTitle>{task.name}</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ mt: 1 }}>
          <TextField select label="Model" value={f.model_pk} slotProps={{ select: { displayEmpty: true }, inputLabel: { shrink: true } }}
            onChange={(e) => setF({ ...f, model_pk: e.target.value, fallback_model_pk: ['', f.fallback_model_pk].includes(e.target.value) ? '' : f.fallback_model_pk })}>
            <MenuItem value="">None: this AI work is unavailable</MenuItem>
            {options(task.model_pk).map(option)}
          </TextField>
          <TextField select label="Fallback model" slotProps={{ select: { displayEmpty: true }, inputLabel: { shrink: true } }} value={f.fallback_model_pk} onChange={set('fallback_model_pk')} disabled={!f.model_pk}
            helperText="Tried once when the model is rate limited, too slow or unreachable. Never for a wrong key, a declined request or a used-up budget.">
            <MenuItem value="">No fallback</MenuItem>
            {options(task.fallback_model_pk).filter((m) => m.id !== f.model_pk).map(option)}
          </TextField>
          {main && fallback && main.id === fallback.id && (
            <Alert severity="warning">Both models are from {main.name}. If that provider is down or its quota is used up, the fallback fails too.</Alert>
          )}
          {main && fallback && LEVELS.indexOf(fallback.max_classification) < LEVELS.indexOf(main.max_classification) && (
            <Alert severity="warning">The fallback may only receive data up to {humanize(fallback.max_classification)}, so projects above that have no fallback.</Alert>
          )}
          <Stack direction="row" spacing={2}>
            <TextField fullWidth label="Time limit per attempt (seconds)" type="number" value={f.timeout_seconds} onChange={set('timeout_seconds')} helperText="5 to 120" />
            <TextField fullWidth label="Retries on the model" type="number" value={f.retry_count} onChange={set('retry_count')} helperText="0 to 3, before the fallback" />
          </Stack>
          <Stack direction="row" spacing={2}>
            <TextField fullWidth label="Max output tokens (optional)" type="number" value={f.max_output_tokens} onChange={set('max_output_tokens')}
              helperText="Empty: the model’s own limit" />
            <TextField fullWidth label="Temperature (optional)" type="number" value={f.temperature} onChange={set('temperature')}
              helperText={f.temperature && without.length ? `Not used by ${without.join(', ')}` : '0 to 2. Empty: the provider’s default'} />
          </Stack>
          <FormControlLabel label="Active" control={<Switch checked={f.is_active} onChange={(e) => setF({ ...f, is_active: e.target.checked })} />} />
          {asks && (
            <Alert severity="info">The new model starts after a second administrator approves it. Until then the current one stays. The other settings apply at once.</Alert>
          )}
          <ActionError error={action.error} />
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button variant="contained" disabled={!ready || action.busy} onClick={() => void save()}>Save</Button>
      </DialogActions>
    </Dialog>
  );
}

function Tasks({ tasks, providers, models, pending, onSaved }: {
  tasks: AITask[]; providers: AIProvider[]; models: AIModel[]; pending: AIChangeRequest[]; onSaved: (pending: AIChangeRequest[]) => void;
}) {
  const [editing, setEditing] = useState<AITask | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const describe = (id: string | null) => {
    const model = models.find((m) => m.id === id);
    if (!model) return null;
    const provider = providers.find((p) => p.id === model.provider_id);
    return { label: `${provider?.name ?? '—'} · ${model.display_name}`, off: !model.is_enabled || !provider?.is_enabled, level: provider?.max_classification };
  };
  const waiting = (key: string, action: AIChangeRequest['action']) => pending.some((c) => c.action === action && c.payload.task === key)
    && <Chip size="small" color="warning" variant="outlined" label="Change pending approval" sx={{ mt: 0.5 }} />;
  const cell = (id: string | null, none: string) => {
    const m = describe(id);
    return (
      <>
        <Typography variant="body2" sx={m ? undefined : muted}>{m?.label ?? none}</Typography>
        {m?.level && <Typography variant="body2" sx={muted}>Data up to {humanize(m.level)}</Typography>}
        {m?.off && <Typography variant="body2" color="error">Switched off</Typography>}
      </>
    );
  };
  return (
    <Card>
      <PanelHeader title="Which model does each kind of AI work" />
      <Typography variant="body2" sx={{ ...muted, px: 2.5, py: 1.5, maxWidth: 860 }}>
        Every call is checked against the project’s data level, the input limit and the monthly budget. A new model or fallback takes
        effect after a second administrator approves it; removing one is immediate.
      </Typography>
      <TableContainer>
        <Table size="small" aria-label="AI tasks" sx={edge}>
          <TableHead>
            <TableRow>
              <TableCell>AI work</TableCell><TableCell>Model</TableCell><TableCell>Fallback</TableCell><TableCell />
            </TableRow>
          </TableHead>
          <TableBody>
            {tasks.map((t) => (
              <TableRow key={t.key} sx={{ verticalAlign: 'top' }}>
                <TableCell sx={{ minWidth: 240 }}>
                  <Typography component="div" variant="body2" sx={{ fontWeight: 600 }}>
                    {t.name}
                    {t.steps.length === 0 && <Chip size="small" label="Not used yet" sx={{ ml: 1 }} />}
                    {!t.is_active && <Chip size="small" color="warning" label="Off" sx={{ ml: 1 }} />}
                  </Typography>
                  <Typography variant="body2" sx={muted}>{t.description}</Typography>
                  {t.steps.length > 0 && (
                    <Button size="small" sx={{ ml: -0.5 }} aria-expanded={open === t.key} aria-label={`What ${t.name} covers`}
                      onClick={() => setOpen(open === t.key ? null : t.key)}>
                      {open === t.key ? 'Hide' : `Covers ${t.steps.length} ${t.steps.length === 1 ? 'step' : 'steps'}`}
                    </Button>
                  )}
                  {open === t.key && (
                    <Box component="ul" sx={{ m: 0, pl: 2.5 }}>
                      {t.steps.map((s) => <Typography key={s} component="li" variant="body2">{s}</Typography>)}
                    </Box>
                  )}
                </TableCell>
                <TableCell sx={{ minWidth: 130 }}>{cell(t.model_pk, 'None')}{waiting(t.key, 'route_task')}</TableCell>
                <TableCell sx={{ minWidth: 130 }}>{cell(t.fallback_model_pk, 'None')}{waiting(t.key, 'set_fallback')}</TableCell>
                <TableCell align="right">
                  <Button size="small" variant="outlined" aria-label={`Change ${t.name}`} onClick={() => setEditing(t)}>Change</Button>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </TableContainer>
      {editing && (
        <TaskDialog task={editing} providers={providers} models={models} onClose={() => setEditing(null)}
          onSaved={(asked) => { setEditing(null); onSaved(asked); }} />
      )}
    </Card>
  );
}

// ---------------------------------------------------------------- four-eyes approvals

function Approvals({ changes, meId, canDecide, refresh }: {
  changes: AIChangeRequest[]; meId?: string; canDecide: boolean; refresh: () => void;
}) {
  const action = useAction();
  const [rejecting, setRejecting] = useState<AIChangeRequest | null>(null);
  const [note, setNote] = useState('');
  const pending = changes.filter((c) => c.status === 'pending');
  if (pending.length === 0) return null;
  return (
    <Card>
      <PanelHeader title="Changes waiting for a second administrator" count={String(pending.length)} />
      <TableContainer>
        <Table size="small" aria-label="Pending approvals" sx={edge}>
          <TableHead>
            <TableRow><TableCell>Change</TableCell><TableCell>Asked by</TableCell><TableCell>When</TableCell><TableCell /></TableRow>
          </TableHead>
          <TableBody>
            {pending.map((c) => {
              const mine = c.created_by === meId;
              return (
                <TableRow key={c.id}>
                  <TableCell>{c.summary}</TableCell>
                  <TableCell>{c.requested_by_name ?? '—'}{mine && ' (you)'}</TableCell>
                  <TableCell sx={{ whiteSpace: 'nowrap' }} title={new Date(c.created_at).toLocaleString()}>{timeAgo(c.created_at)}</TableCell>
                  <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}>
                    {mine ? (
                      <>
                        <Chip size="small" label="Waiting for another administrator" sx={{ mr: 1 }} />
                        <Button size="small" disabled={action.busy || !canDecide}
                          onClick={() => void action.run(() => endpoints.cancelAiChange(c.id), refresh)}>Cancel</Button>
                      </>
                    ) : (
                      <>
                        <Button size="small" variant="contained" disabled={action.busy || !canDecide}
                          onClick={() => void action.run(() => endpoints.approveAiChange(c.id), refresh)}>Approve</Button>
                        <Button size="small" color="error" disabled={action.busy || !canDecide} sx={{ ml: 1 }}
                          onClick={() => { setNote(''); setRejecting(c); }}>Reject</Button>
                      </>
                    )}
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </TableContainer>
      <ActionError error={action.error} />
      {rejecting && (
        <Dialog open onClose={() => setRejecting(null)} fullWidth maxWidth="sm">
          <DialogTitle>Reject change</DialogTitle>
          <DialogContent>
            <Typography sx={{ mb: 2 }}>{rejecting.summary}</Typography>
            <TextField label="Reason" value={note} onChange={(e) => setNote(e.target.value)} fullWidth multiline minRows={2} required />
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setRejecting(null)}>Cancel</Button>
            <Button color="error" variant="contained" disabled={!note.trim() || action.busy}
              onClick={() => void action.run(() => endpoints.rejectAiChange(rejecting.id, note.trim()), () => { setRejecting(null); refresh(); })}>
              Reject
            </Button>
          </DialogActions>
        </Dialog>
      )}
    </Card>
  );
}

function History({ changes }: { changes: AIChangeRequest[] }) {
  const decided = changes.filter((c) => c.status !== 'pending');
  return (
    <Card>
      <PanelHeader title="Approval history" count={decided.length ? String(decided.length) : undefined} />
      <Typography variant="body2" sx={{ ...muted, px: 2.5, py: 1.5, maxWidth: 860 }}>
        Switching on a provider, giving a task a new model or fallback, or letting a provider retry declined requests on
        another of its models takes effect only when a different administrator, signed in with MFA, approves it.
      </Typography>
      {decided.length === 0 ? <Box sx={{ px: 2.5, pb: 1.5 }}><Empty>No decisions yet.</Empty></Box> : (
        <TableContainer>
          <Table size="small" aria-label="Approval history" sx={edge}>
            <TableHead>
              <TableRow>
                <TableCell>Change</TableCell><TableCell>Asked by</TableCell><TableCell>Decision</TableCell>
                <TableCell>Decided by</TableCell><TableCell>When</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {decided.map((c) => (
                <TableRow key={c.id}>
                  <TableCell>
                    {c.summary}
                    {c.decision_note && <Typography variant="body2" sx={muted}>Reason: {c.decision_note}</Typography>}
                  </TableCell>
                  <TableCell>{c.requested_by_name ?? '—'}</TableCell>
                  <TableCell><StatusChip value={c.status} /></TableCell>
                  <TableCell>{c.decided_by_name ?? '—'}</TableCell>
                  <TableCell sx={{ whiteSpace: 'nowrap' }}>{timeAgo(c.decided_at ?? c.created_at)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableContainer>
      )}
    </Card>
  );
}

// ---------------------------------------------------------------- usage

function Figure({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <Typography component="dt" variant="body2" sx={muted}>{label}</Typography>
      <Typography component="dd" sx={{ m: 0, fontWeight: 600, fontSize: 18 }}>{value}</Typography>
    </div>
  );
}

const seconds = (ms: number | null) => (ms === null ? '—' : `${(ms / 1000).toFixed(1)} s`);
const BREAKDOWNS = { task: 'AI work', step: 'Step', provider_name: 'Provider', model_id: 'Model' } as const;
type Breakdown = keyof typeof BREAKDOWNS;

/** Known costs; calls on a model without a price are named, never counted as free. */
function cost(usd: number, unpriced: number): string {
  if (unpriced === 0) return `$${usd.toFixed(2)}`;
  return usd > 0 ? `$${usd.toFixed(2)} + ${unpriced} without a price` : 'Price not set';
}

function groupRows(rows: AIUsageRow[], by: Breakdown) {
  const groups = new Map<string, Omit<AIUsageRow, 'cost_usd'> & { cost: number; time: number }>();
  for (const r of rows) {
    const time = (r.avg_latency_ms ?? 0) * r.succeeded;
    const g = groups.get(r[by]);
    if (!g) {
      groups.set(r[by], { ...r, cost: Number(r.cost_usd), time });
      continue;
    }
    for (const k of ['calls', 'succeeded', 'failed', 'fallback_calls', 'input_tokens', 'output_tokens', 'unpriced_calls'] as const) g[k] += r[k];
    g.cost += Number(r.cost_usd);
    g.time += time;
  }
  // The heaviest use first.
  return [...groups.entries()].sort(([, a], [, b]) => b.input_tokens + b.output_tokens - a.input_tokens - a.output_tokens);
}

function Usage({ tasks }: { tasks: AITask[] }) {
  const [by, setBy] = useState<Breakdown>('task');
  const [tick, setTick] = useState(0);
  const usage = useApi(endpoints.aiUsage, `usage|${tick}`);
  const [limit, setLimit] = useState('');
  const action = useAction();
  return (
    <Card>
      <PanelHeader title="Usage this month" />
      <Loadable state={usage}>
        {(u) => {
          const sum = (pick: (r: (typeof u.rows)[number]) => number) => u.rows.reduce((n, r) => n + pick(r), 0);
          const used = u.monthly_token_limit ? Math.min(100, (u.month_tokens / u.monthly_token_limit) * 100) : null;
          const rows = groupRows(u.rows, by);
          const label = (key: string) => by === 'task' ? tasks.find((t) => t.key === key)?.name ?? humanize(key) : by === 'step' ? humanize(key) : key;
          return (
            <>
              <Box sx={{ p: 2.5 }}>
                <Box component="dl" sx={{ m: 0, display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr 1fr', md: 'repeat(4, 1fr)' } }}>
                  <Figure label="Requests" value={u.executions.toLocaleString()} />
                  <Figure label="Succeeded" value={u.succeeded.toLocaleString()} />
                  <Figure label="Failed or blocked" value={u.failed.toLocaleString()} />
                  <Figure label="Used the fallback" value={u.executions ? `${u.used_fallback} (${Math.round((u.used_fallback / u.executions) * 100)}%)` : '0'} />
                  <Figure label="Tokens in" value={sum((r) => r.input_tokens).toLocaleString()} />
                  <Figure label="Tokens out" value={sum((r) => r.output_tokens).toLocaleString()} />
                  <Figure label="Estimated cost" value={cost(sum((r) => Number(r.cost_usd)), sum((r) => r.unpriced_calls))} />
                  <Figure label="Average time" value={seconds(u.avg_duration_ms)} />
                </Box>
                <Stack direction={{ xs: 'column', md: 'row' }} sx={{ mt: 2.5, gap: 2, alignItems: { md: 'center' } }}>
                  <Box sx={{ flexGrow: 1 }}>
                    <Typography variant="body2">
                      {u.monthly_token_limit !== null
                        ? `${u.month_tokens.toLocaleString()} of ${u.monthly_token_limit.toLocaleString()} tokens allowed this month`
                        : 'No monthly limit set'}
                    </Typography>
                    {used !== null && (
                      <LinearProgress variant="determinate" value={used} color={used >= 90 ? 'error' : 'primary'} aria-label="Monthly limit used"
                        sx={{ mt: 0.75, height: 6, maxWidth: 480, bgcolor: 'divider' }} />
                    )}
                  </Box>
                  <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
                    <TextField size="small" type="number" label="Monthly token limit (all projects)" value={limit} sx={{ width: 280 }}
                      onChange={(e) => setLimit(e.target.value)} />
                    <Button variant="outlined" disabled={limit === '' || action.busy} sx={{ whiteSpace: 'nowrap' }}
                      onClick={() => void action.run(() => endpoints.setAiBudget(Number(limit)), () => { setLimit(''); setTick((t) => t + 1); })}>
                      Set limit
                    </Button>
                  </Stack>
                </Stack>
                <ActionError error={action.error} />
              </Box>
              {rows.length === 0 ? <Box sx={{ px: 2.5, pb: 2 }}><Empty>No AI calls this month.</Empty></Box> : (
                <TableContainer sx={{ borderTop: 1, borderColor: 'divider' }}>
                  <TextField select size="small" label="Show by" value={by} sx={{ m: 2.5, mb: 1, width: 200 }}
                    onChange={(e) => setBy(e.target.value as Breakdown)}>
                    {Object.entries(BREAKDOWNS).map(([k, l]) => <MenuItem key={k} value={k}>{l}</MenuItem>)}
                  </TextField>
                  <Table size="small" aria-label="AI usage" sx={edge}>
                    <TableHead>
                      <TableRow>
                        <TableCell>{BREAKDOWNS[by]}</TableCell><TableCell align="right">Attempts</TableCell>
                        <TableCell align="right">Failed</TableCell><TableCell align="right">Fallback</TableCell>
                        <TableCell align="right">Tokens<br />in / out</TableCell>
                        <TableCell align="right">Average<br />time</TableCell><TableCell align="right">Estimated<br />cost</TableCell>
                      </TableRow>
                    </TableHead>
                    <TableBody>
                      {rows.map(([key, r]) => (
                        <TableRow key={key}>
                          <TableCell>{label(key)}</TableCell>
                          <TableCell align="right">{r.calls}</TableCell>
                          <TableCell align="right" sx={r.failed ? { color: 'error.main', fontWeight: 600 } : undefined}>{r.failed}</TableCell>
                          <TableCell align="right">{r.fallback_calls}</TableCell>
                          <TableCell align="right">{r.input_tokens.toLocaleString()} / {r.output_tokens.toLocaleString()}</TableCell>
                          <TableCell align="right">{seconds(r.succeeded ? r.time / r.succeeded : null)}</TableCell>
                          <TableCell align="right">{cost(r.cost, r.unpriced_calls)}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </TableContainer>
              )}
            </>
          );
        }}
      </Loadable>
    </Card>
  );
}

// ---------------------------------------------------------------- page

const TABS: [string, string][] = [
  ['tasks', 'Models by task'], ['providers', 'Providers and models'], ['usage', 'Usage'], ['history', 'Approval history'],
];

function AiAdmin() {
  const { me } = useSession();
  const [params, setParams] = useSearchParams();
  const tab = TABS.find(([key]) => key === params.get('tab'))?.[0] ?? 'tasks';
  const [tick, setTick] = useState(0);
  const refresh = () => setTick((t) => t + 1);
  const providers = useApi(endpoints.aiProviders, `p|${tick}`);
  const models = useApi(endpoints.aiModels, `m|${tick}`);
  const tasks = useApi(endpoints.aiTasks, `t|${tick}`);
  const changes = useApi(endpoints.aiChanges, `c|${tick}`);
  const [notice, setNotice] = useState<string>();
  const announce = (asked: AIChangeRequest[]) => setNotice(asked.length
    ? `Sent for approval: ${asked.map((c) => c.summary).join('; ')}. It takes effect when another administrator approves it.` : undefined);
  const submit: Submit = (fn) => async () => {
    setNotice(undefined);
    const result = await fn();
    if (isRequest(result)) announce([result]);
  };
  const mfa = Boolean(me?.mfa_verified);
  if (me && !me.permissions.includes('ai.configure')) {
    return <Alert severity="info">AI providers are managed by a platform administrator.</Alert>;
  }
  return (
    <Stack spacing={3}>
      {!mfa && (
        <Alert severity="warning">
          You are signed in without multi-factor authentication. You can view these settings, but changing or approving them needs MFA.
        </Alert>
      )}
      {notice && <Alert severity="info" onClose={() => setNotice(undefined)}>{notice}</Alert>}
      <Loadable state={tasks}>
        {(ts) => {
          const missing = ts.filter((t) => t.steps.length > 0 && t.is_active && !t.model_pk);
          return missing.length > 0 && (
            <Alert severity="warning">
              No model is set for {missing.map((t) => t.name).join(', ')}, so that AI work shows an error when someone uses it.
            </Alert>
          );
        }}
      </Loadable>
      <Loadable state={changes}>
        {(cs) => {
          const pending = cs.filter((c) => c.status === 'pending');
          return (
            <>
              <Approvals changes={cs} meId={me?.user.id} canDecide={mfa} refresh={refresh} />
              <Tabs value={tab} onChange={(_, key: string) => setParams({ tab: key }, { replace: true })} variant="scrollable"
                aria-label="AI settings" sx={{ borderBottom: 1, borderColor: 'divider' }}>
                {TABS.map(([key, label]) => <Tab key={key} value={key} label={label} id={`ai-tab-${key}`} aria-controls="ai-panel" />)}
              </Tabs>
              <Stack spacing={3} role="tabpanel" id="ai-panel" aria-labelledby={`ai-tab-${tab}`}>
                {(tab === 'tasks' || tab === 'providers') && (
                  <Loadable state={providers}>
                    {(ps) => (
                      <Loadable state={models}>
                        {(ms) => (
                          <Loadable state={tasks}>
                            {(ts) => tab === 'tasks' ? (
                              <Tasks tasks={ts} providers={ps} models={ms} pending={pending}
                                onSaved={(asked) => { announce(asked); refresh(); }} />
                            ) : (
                              <>
                                <Providers providers={ps} models={ms} tasks={ts} pending={pending} refresh={refresh} submit={submit} />
                                <Models providers={ps} models={ms} tasks={ts} refresh={refresh} submit={submit} />
                              </>
                            )}
                          </Loadable>
                        )}
                      </Loadable>
                    )}
                  </Loadable>
                )}
                {tab === 'usage' && <Loadable state={tasks}>{(ts) => <Usage tasks={ts} />}</Loadable>}
                {tab === 'history' && <History changes={cs} />}
              </Stack>
            </>
          );
        }}
      </Loadable>
    </Stack>
  );
}

export function AiProvidersPage() {
  return (
    <Stack spacing={3} sx={{ maxWidth: 1280 }}>
      <div>
        <Typography variant="h1" gutterBottom>AI providers</Typography>
        <Typography sx={{ ...muted, maxWidth: 760 }}>
          Which AI models the platform may use, for which tasks and which data. Every change is audited. AI only suggests;
          people confirm and approve.
        </Typography>
      </div>
      <RequireUser><AiAdmin /></RequireUser>
    </Stack>
  );
}
