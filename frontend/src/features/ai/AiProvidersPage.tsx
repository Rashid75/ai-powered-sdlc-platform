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
import type { AIChangeRequest, AIModel, AIProvider, AIRoute } from '../../shared/api/types';
import { useApi } from '../../shared/api/useApi';
import { ActionError, Empty, Loadable, PanelHeader, StatusChip } from '../../shared/ui/common';
import { timeAgo } from '../../shared/ui/dates';
import { humanize } from '../../shared/ui/format';
import { useAction } from '../../shared/ui/useAction';
import { RequireUser } from '../session/RequireUser';
import { useSession } from '../session/useSession';

const muted = { color: 'text.secondary' } as const;

const TASKS: [string, string][] = [
  ['requirement_analysis', 'AI analysis: gaps, ambiguities, risks and questions'],
  ['answer_synthesis', 'Final answer: combine answers, replies and discussion into a draft'],
  ['answer_assist', 'Answer help: draft an assignee\'s answer from their notes'],
  ['answer_check', 'Answer check: contradictions and undecided points'],
  ['requirement_generation', 'Generate: user stories, NFRs, rules and edge cases'],
  ['quality_check', 'Quality check: completeness, clarity and testability'],
  ['document_extraction', 'Documents: read uploaded files'],
];
const KINDS: [AIProvider['kind'], string][] = [
  ['anthropic', 'Anthropic (Claude)'],
  ['openai_compatible', 'In-region gateway (chat-completions API)'],
  ['local_heuristic', 'Local rules engine (offline)'],
];
const LEVELS = ['internal', 'confidential', 'restricted'] as const;
const LOCAL = 'local_heuristic';
/** Lines the first and last column up with the card's title bar. */
const edge = { '& th:first-of-type, & td:first-of-type': { pl: 2.5 }, '& th:last-of-type, & td:last-of-type': { pr: 2.5 } } as const;

const kindLabel = (kind: string) => KINDS.find(([k]) => k === kind)?.[1] ?? humanize(kind);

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
    kind: provider?.kind ?? 'openai_compatible',
    base_url: provider?.base_url ?? '',
    secret_ref: provider?.secret_ref ?? '',
    data_residency: provider?.data_residency ?? '',
    max_classification: provider?.max_classification ?? 'internal',
    classification_justification: provider?.classification_justification ?? '',
    inference_geo: provider?.inference_geo ?? '',
    notes: provider?.notes ?? '',
  });
  const action = useAction();
  const set = (k: keyof ProviderForm) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const external = f.kind !== LOCAL;
  const needsReason = external && f.max_classification !== 'internal';
  const body = {
    name: f.name,
    base_url: f.kind === 'openai_compatible' ? f.base_url || null : null,
    secret_ref: external ? f.secret_ref || null : null,
    data_residency: f.data_residency,
    max_classification: f.max_classification,
    classification_justification: f.classification_justification || null,
    inference_geo: f.kind === 'anthropic' ? f.inference_geo || null : null,
    notes: f.notes || null,
  };
  const refOk = !external || /^AI_[A-Z0-9_]{1,36}$/.test(f.secret_ref);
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
          <TextField select label="Type" value={f.kind} onChange={set('kind')} disabled={Boolean(provider)}>
            {KINDS.map(([k, label]) => <MenuItem key={k} value={k}>{label}</MenuItem>)}
          </TextField>
          {f.kind === 'openai_compatible' && (
            <TextField label="Gateway URL" value={f.base_url} onChange={set('base_url')} placeholder="https://ai-gateway.example.internal/v1"
              error={Boolean(f.base_url) && !urlOk}
              helperText={`https on the standard port, no user name or password in the address. The server sends the key only to hosts listed in APP_SECRET_HOSTS_${f.secret_ref || 'AI_<NAME>'}. Prefer a gateway hosted in KSA, UAE or Bahrain.`} />
          )}
          {external && (
            <TextField label="Secret name" value={f.secret_ref}
              onChange={(e) => setF({ ...f, secret_ref: e.target.value.toUpperCase().replace(/[^A-Z0-9_]/g, '_') })}
              error={Boolean(f.secret_ref) && !refOk}
              helperText={`Starts with AI_. The API key is never entered here: the server reads it from APP_SECRET_${f.secret_ref || 'AI_<NAME>'}, filled by your secrets manager.`} />
          )}
          {f.kind === 'anthropic' && (
            <Alert severity="info">Calls always go to api.anthropic.com. Allow that host in APP_SECRET_HOSTS_{f.secret_ref || 'AI_<NAME>'}.</Alert>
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
              helperText="Required above Internal for a provider outside the platform: DPIA, data-residency or cross-border approval reference." />
          )}
          <TextField label="Notes (optional)" value={f.notes} onChange={set('notes')} />
          {!provider && external && (
            <Alert severity="info">The provider is added switched off. Switching it on needs a second administrator’s approval.</Alert>
          )}
          {provider?.is_enabled && provider.kind !== LOCAL && guarded(f) !== guarded({ ...f, base_url: provider.base_url ?? '', secret_ref: provider.secret_ref ?? '', max_classification: provider.max_classification }) && (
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

/** Asks before deleting; the API refuses anything still routed and records the deletion. */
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

/** Tasks currently routed to any of the given models. */
const tasksOn = (routes: AIRoute[], modelIds: string[]) =>
  routes.filter((r) => modelIds.includes(r.model_pk)).map((r) => humanize(r.task));

function DeleteButton({ label, blockedBy, onClick }: { label: string; blockedBy: string | null; onClick: () => void }) {
  const button = (
    <Button size="small" color="error" disabled={blockedBy !== null} onClick={onClick} aria-label={label}>Delete</Button>
  );
  return blockedBy ? <Tooltip title={blockedBy}><span>{button}</span></Tooltip> : button;
}

function Providers({ providers, models, routes, pending, refresh, submit }: {
  providers: AIProvider[]; models: AIModel[]; routes: AIRoute[]; pending: AIChangeRequest[]; refresh: () => void; submit: Submit;
}) {
  const [editing, setEditing] = useState<AIProvider | 'new' | null>(null);
  const [deleting, setDeleting] = useState<AIProvider | null>(null);
  const action = useAction();
  const modelsOf = (id: string) => models.filter((m) => m.provider_id === id);
  const blocked = (p: AIProvider) => {
    if (p.kind === LOCAL) return 'The local rules engine is the fallback for every task and cannot be deleted.';
    const tasks = tasksOn(routes, modelsOf(p.id).map((m) => m.id));
    return tasks.length ? `Handles ${tasks.join(', ')}. Route those tasks elsewhere first.` : null;
  };
  return (
    <Card>
      <PanelHeader title="Providers" count={String(providers.length)}
        action={<Button size="small" variant="outlined" onClick={() => setEditing('new')}>+ Add provider</Button>} />
      <ActionError error={action.error} />
      <List disablePadding aria-label="Providers">
        {providers.map((p, i) => (
          <ListItem key={p.id} divider={i < providers.length - 1} sx={{ display: 'block', px: 2.5, py: 2 }}>
            <Stack direction="row" sx={{ alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
              <Box sx={{ flexGrow: 1 }}>
                <Typography sx={{ fontWeight: 600 }}>{p.name}</Typography>
                <Typography variant="body2" sx={muted}>{kindLabel(p.kind)}</Typography>
              </Box>
              {pending.some((c) => c.target_id === p.id) && <Chip size="small" color="warning" variant="outlined" label="Pending approval" />}
              <Button size="small" aria-label={`Edit ${p.name}`} onClick={() => setEditing(p)}>Edit</Button>
              <DeleteButton label={`Delete ${p.name}`} blockedBy={blocked(p)} onClick={() => setDeleting(p)} />
              <FormControlLabel label={p.is_enabled ? 'On' : 'Off'} sx={{ m: 0, '& .MuiFormControlLabel-label': { minWidth: 24, fontSize: 14 } }} control={
                <Switch checked={p.is_enabled} disabled={action.busy} slotProps={{ input: { 'aria-label': `Enable ${p.name}` } }}
                  onChange={(e) => void action.run(submit(() => endpoints.updateAiProvider(p.id, { is_enabled: e.target.checked })), refresh)} />
              } />
            </Stack>
            <Box component="dl" sx={{ m: 0, mt: 1.5, display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr', lg: 'repeat(4, 1fr)' } }}>
              <Setting label="Data processed in">{p.data_residency}</Setting>
              <Setting label="Highest data level">{humanize(p.max_classification)}</Setting>
              {p.kind === LOCAL ? <Setting label="API key">Not needed</Setting> : (
                <>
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
                </>
              )}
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

function ModelDialog({ providers, onClose, onSaved }: { providers: AIProvider[]; onClose: () => void; onSaved: () => void }) {
  const external = providers.filter((p) => p.kind !== LOCAL);
  const [f, setF] = useState({
    provider_id: external[0]?.id ?? '', model_id: '', display_name: '', effort: '', max_output_tokens: '16000',
    input_cost_per_mtok: '0', output_cost_per_mtok: '0', allow_refusal_fallback: false,
  });
  const action = useAction();
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const provider = providers.find((p) => p.id === f.provider_id);
  const ready = f.provider_id && f.model_id.trim().length >= 2 && f.display_name.trim().length >= 2;
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="sm">
      <DialogTitle>Add model</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ mt: 1 }}>
          <TextField select label="Provider" value={f.provider_id} onChange={set('provider_id')}
            helperText={external.length === 0 ? 'Add a provider first.' : undefined}>
            {external.map((p) => <MenuItem key={p.id} value={p.id}>{p.name}</MenuItem>)}
          </TextField>
          <TextField label="Model ID" value={f.model_id} onChange={set('model_id')}
            placeholder={provider?.kind === 'anthropic' ? 'e.g. claude-opus-5-5' : 'The model name your gateway expects'} />
          <TextField label="Display name" value={f.display_name} onChange={set('display_name')} />
          <TextField select label="Effort (optional)" value={f.effort} onChange={set('effort')}>
            <MenuItem value="">Provider default</MenuItem>
            {['low', 'medium', 'high', 'xhigh', 'max'].map((e) => <MenuItem key={e} value={e}>{humanize(e)}</MenuItem>)}
          </TextField>
          <Stack direction="row" spacing={2}>
            <TextField label="Max output tokens" type="number" value={f.max_output_tokens} onChange={set('max_output_tokens')} />
            <TextField label="Input USD / M tokens" type="number" value={f.input_cost_per_mtok} onChange={set('input_cost_per_mtok')} />
            <TextField label="Output USD / M tokens" type="number" value={f.output_cost_per_mtok} onChange={set('output_cost_per_mtok')} />
          </Stack>
          <FormControlLabel
            control={<Checkbox checked={f.allow_refusal_fallback} onChange={(e) => setF({ ...f, allow_refusal_fallback: e.target.checked })} />}
            label="Allow the provider to retry a declined request on another of its models" />
          <Typography variant="caption" sx={muted}>
            Off by default: a fallback model is one more model processing your data, so a second administrator must approve it.
          </Typography>
          <ActionError error={action.error} />
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button variant="contained" disabled={!ready || action.busy}
          onClick={() => void action.run(() => endpoints.createAiModel({
            provider_id: f.provider_id, model_id: f.model_id.trim(), display_name: f.display_name.trim(),
            effort: f.effort || null, max_output_tokens: Number(f.max_output_tokens),
            input_cost_per_mtok: f.input_cost_per_mtok, output_cost_per_mtok: f.output_cost_per_mtok,
            allow_refusal_fallback: f.allow_refusal_fallback,
          }), onSaved)}>
          Add
        </Button>
      </DialogActions>
    </Dialog>
  );
}

function Models({ providers, models, routes, refresh, submit }: {
  providers: AIProvider[]; models: AIModel[]; routes: AIRoute[]; refresh: () => void; submit: Submit;
}) {
  const [adding, setAdding] = useState(false);
  const [deleting, setDeleting] = useState<AIModel | null>(null);
  const blocked = (m: AIModel) => {
    const tasks = tasksOn(routes, [m.id]);
    return tasks.length ? `Handles ${tasks.join(', ')}. Route those tasks elsewhere first.` : null;
  };
  const action = useAction();
  const name = (id: string) => providers.find((p) => p.id === id)?.name ?? '—';
  return (
    <Card>
      <PanelHeader title="Models" count={String(models.length)}
        action={<Button size="small" variant="outlined" onClick={() => setAdding(true)}>+ Add model</Button>} />
      <TableContainer>
        <Table size="small" aria-label="Models" sx={edge}>
          <TableHead>
            <TableRow>
              <TableCell>Model</TableCell><TableCell>Provider</TableCell><TableCell>Effort</TableCell>
              <TableCell align="right">USD per M tokens, in / out</TableCell><TableCell align="right">Enabled</TableCell><TableCell />
            </TableRow>
          </TableHead>
          <TableBody>
            {models.map((m) => (
              <TableRow key={m.id}>
                <TableCell>
                  <Typography variant="body2" sx={{ fontWeight: 600 }}>{m.display_name}</Typography>
                  {m.model_id !== m.display_name && <Typography variant="body2" sx={muted}>{m.model_id}</Typography>}
                </TableCell>
                <TableCell>{name(m.provider_id)}</TableCell>
                <TableCell>{m.effort ? humanize(m.effort) : 'Default'}</TableCell>
                <TableCell align="right">{Number(m.input_cost_per_mtok)} / {Number(m.output_cost_per_mtok)}</TableCell>
                <TableCell align="right">
                  <Switch checked={m.is_enabled} disabled={action.busy} slotProps={{ input: { 'aria-label': `Enable ${m.display_name}` } }}
                    onChange={(e) => void action.run(submit(() => endpoints.updateAiModel(m.id, { is_enabled: e.target.checked })), refresh)} />
                </TableCell>
                <TableCell align="right">
                  <DeleteButton label={`Delete ${m.display_name}`} blockedBy={blocked(m)} onClick={() => setDeleting(m)} />
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </TableContainer>
      <ActionError error={action.error} />
      {adding && <ModelDialog providers={providers} onClose={() => setAdding(false)} onSaved={() => { setAdding(false); refresh(); }} />}
      {deleting && (
        <ConfirmDelete title={`Delete ${deleting.display_name}?`} onClose={() => { setDeleting(null); refresh(); }}
          onConfirm={() => endpoints.deleteAiModel(deleting.id)}>
          Model <strong>{deleting.model_id}</strong> on {name(deleting.provider_id)} is removed. Pending approvals for it are cancelled.
        </ConfirmDelete>
      )}
    </Card>
  );
}

// ---------------------------------------------------------------- routing

function Routing({ routes, providers, models, pending, refresh, submit }: {
  routes: AIRoute[]; providers: AIProvider[]; models: AIModel[]; pending: AIChangeRequest[]; refresh: () => void; submit: Submit;
}) {
  const action = useAction();
  const provider = (m: AIModel) => providers.find((p) => p.id === m.provider_id);
  // Only models whose provider and model are both switched on can take a task.
  const usable = models.filter((m) => m.is_enabled && provider(m)?.is_enabled);
  return (
    <Card>
      <PanelHeader title="Which model does each task" />
      <Typography variant="body2" sx={{ ...muted, px: 2.5, py: 1.5, maxWidth: 860 }}>
        A task with no model uses the local rules engine. Sending a task to an external model takes effect only after a second
        administrator approves it; moving it back is immediate. Every call is checked against the project's data
        classification, the input limit and the monthly budget, and never falls back to an unapproved model.
      </Typography>
      <TableContainer>
        <Table size="small" aria-label="Task routing" sx={edge}>
          <TableHead>
            <TableRow><TableCell>Task</TableCell><TableCell>Model</TableCell><TableCell>Highest data level</TableCell></TableRow>
          </TableHead>
          <TableBody>
            {TASKS.map(([task, label]) => {
              const route = routes.find((r) => r.task === task);
              const [name, detail] = label.split(': ');
              return (
                <TableRow key={task}>
                  <TableCell sx={{ minWidth: 240 }}>
                    <Typography variant="body2" sx={{ fontWeight: 600 }}>{name}</Typography>
                    <Typography variant="body2" sx={muted}>{detail && detail.charAt(0).toUpperCase() + detail.slice(1)}</Typography>
                  </TableCell>
                  <TableCell sx={{ minWidth: 280 }}>
                    <TextField select size="small" fullWidth value={route?.model_pk ?? ''} disabled={action.busy}
                      slotProps={{ htmlInput: { 'aria-label': `Model for ${label}` } }}
                      onChange={(e) => void action.run(submit(() => endpoints.setAiRoute(task, e.target.value)), refresh)}>
                      {!route && <MenuItem value="">Local rules engine (default)</MenuItem>}
                      {usable.map((m) => <MenuItem key={m.id} value={m.id}>{provider(m)?.name} · {m.display_name}</MenuItem>)}
                      {route && !usable.some((m) => m.id === route.model_pk) && (
                        <MenuItem value={route.model_pk} disabled>{route.provider_name} · {route.model_name} (switched off)</MenuItem>
                      )}
                    </TextField>
                  </TableCell>
                  <TableCell>
                    {route ? humanize(route.max_classification) : 'Restricted (no data leaves)'}
                    {pending.some((c) => c.action === 'route_task' && c.payload.task === task) && (
                      <Chip size="small" color="warning" variant="outlined" label="Change pending approval" sx={{ ml: 1 }} />
                    )}
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </TableContainer>
      <ActionError error={action.error} />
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
        Switching on an external provider, sending a task to an external model, or letting a model fall back to another model
        takes effect only when a different administrator, signed in with MFA, approves it.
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

function Usage() {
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
          const rows = [...u.rows].sort((a, b) => b.input_tokens + b.output_tokens - a.input_tokens - a.output_tokens);
          return (
            <>
              <Box sx={{ p: 2.5 }}>
                <Box component="dl" sx={{ m: 0, display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr 1fr', md: 'repeat(4, 1fr)' } }}>
                  <Figure label="Tokens sent to models" value={u.month_tokens.toLocaleString()} />
                  <Figure label="Calls" value={sum((r) => r.calls).toLocaleString()} />
                  <Figure label="Blocked or failed" value={sum((r) => r.blocked_or_failed).toLocaleString()} />
                  <Figure label="Cost" value={`$${sum((r) => Number(r.cost_usd)).toFixed(2)}`} />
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
                  <Table size="small" aria-label="AI usage" sx={edge}>
                    <TableHead>
                      <TableRow>
                        <TableCell>Task</TableCell><TableCell>Model</TableCell><TableCell align="right">Calls</TableCell>
                        <TableCell align="right">Tokens in</TableCell><TableCell align="right">Tokens out</TableCell>
                        <TableCell align="right">Blocked or failed</TableCell><TableCell align="right">Cost USD</TableCell>
                      </TableRow>
                    </TableHead>
                    <TableBody>
                      {rows.map((r) => (
                        <TableRow key={`${r.task}|${r.model_id}`}>
                          <TableCell>{humanize(r.task)}</TableCell>
                          <TableCell>{r.model_id}</TableCell>
                          <TableCell align="right">{r.calls}</TableCell>
                          <TableCell align="right">{r.input_tokens.toLocaleString()}</TableCell>
                          <TableCell align="right">{r.output_tokens.toLocaleString()}</TableCell>
                          <TableCell align="right" sx={r.blocked_or_failed ? { color: 'error.main', fontWeight: 600 } : undefined}>{r.blocked_or_failed}</TableCell>
                          <TableCell align="right">{r.cost_usd}</TableCell>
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
  ['tasks', 'Tasks'], ['providers', 'Providers and models'], ['usage', 'Usage'], ['history', 'Approval history'],
];

function AiAdmin() {
  const { me } = useSession();
  const [params, setParams] = useSearchParams();
  const tab = TABS.find(([key]) => key === params.get('tab'))?.[0] ?? 'tasks';
  const [tick, setTick] = useState(0);
  const refresh = () => setTick((t) => t + 1);
  const providers = useApi(endpoints.aiProviders, `p|${tick}`);
  const models = useApi(endpoints.aiModels, `m|${tick}`);
  const routes = useApi(endpoints.aiRoutes, `r|${tick}`);
  const changes = useApi(endpoints.aiChanges, `c|${tick}`);
  const [notice, setNotice] = useState<string>();
  const submit: Submit = (fn) => async () => {
    setNotice(undefined);
    const result = await fn();
    if (isRequest(result)) setNotice(`Sent for approval: ${result.summary}. It takes effect when another administrator approves it.`);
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
      <Loadable state={routes}>
        {(rs) => {
          const external = rs.filter((r) => r.provider_kind !== LOCAL);
          return external.length === 0
            ? <Alert severity="info">No external model is connected. Every AI step runs on the local rules engine inside the platform, so no data leaves the deployment.</Alert>
            : <Alert severity="warning">{external.length === 1 ? '1 task sends' : `${external.length} tasks send`} requirement content to an external model. Check each provider’s approval before enabling more.</Alert>;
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
                          <Loadable state={routes}>
                            {(rs) => tab === 'tasks' ? (
                              <Routing routes={rs} providers={ps} models={ms} pending={pending} refresh={refresh} submit={submit} />
                            ) : (
                              <>
                                <Providers providers={ps} models={ms} routes={rs} pending={pending} refresh={refresh} submit={submit} />
                                <Models providers={ps} models={ms} routes={rs} refresh={refresh} submit={submit} />
                              </>
                            )}
                          </Loadable>
                        )}
                      </Loadable>
                    )}
                  </Loadable>
                )}
                {tab === 'usage' && <Usage />}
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
