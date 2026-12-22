import BlockOutlined from '@mui/icons-material/BlockOutlined';
import CheckCircleOutlined from '@mui/icons-material/CheckCircleOutlined';
import EditOutlined from '@mui/icons-material/EditOutlined';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Card from '@mui/material/Card';
import Chip from '@mui/material/Chip';
import Grid from '@mui/material/Grid';
import List from '@mui/material/List';
import ListItem from '@mui/material/ListItem';
import ListItemButton from '@mui/material/ListItemButton';
import MenuItem from '@mui/material/MenuItem';
import Stack from '@mui/material/Stack';
import { useTheme } from '@mui/material/styles';
import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableHead from '@mui/material/TableHead';
import TableRow from '@mui/material/TableRow';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import useMediaQuery from '@mui/material/useMediaQuery';
import { useState, type ReactNode } from 'react';
import { useSearchParams } from 'react-router';

import { RequireUser } from '../features/session/RequireUser';
import { useSession } from '../features/session/useSession';
import { PeopleEditor } from '../features/templates/PeopleEditor';
import { endpoints } from '../shared/api/endpoints';
import type { Template } from '../shared/api/types';
import { useApi } from '../shared/api/useApi';
import { Empty, Loadable, PanelHeader } from '../shared/ui/common';
import { humanize } from '../shared/ui/format';

const muted = { color: 'text.secondary' } as const;

const AI_ACTIONS: Record<string, string> = {
  suggest_stakeholders: 'Suggest stakeholders',
  draft_questions: 'Draft clarification questions',
  generate_drafts: 'Draft stories, rules and other items',
  send_questions_without_review: 'Send questions without a person checking them',
  auto_assign_reviewers: 'Assign reviewers automatically',
  auto_stage_transition: 'Move a requirement to the next stage',
};

function Fact({ label, value, note }: { label: string; value: ReactNode; note?: string }) {
  return (
    <div>
      <Typography component="dt" variant="body2" sx={muted}>{label}</Typography>
      <Typography component="dd" sx={{ m: 0, fontWeight: 600, fontSize: 18 }}>
        {value}
        {note && <Typography component="span" variant="body2" sx={{ ...muted, ml: 0.75 }}>{note}</Typography>}
      </Typography>
    </div>
  );
}

function Summary({ t }: { t: Template }) {
  const mandatory = t.question_bank.filter((q) => q.mandatory).length;
  return (
    <Card>
      <Box sx={{ p: 2.5 }}>
        <Stack direction="row" sx={{ alignItems: 'center', gap: 1, flexWrap: 'wrap' }}>
          <Typography variant="h2">{t.name}</Typography>
          <Chip size="small" variant="outlined" label={`Version ${t.version}`} />
        </Stack>
        {t.description && <Typography variant="body2" sx={{ ...muted, mt: 0.5, maxWidth: 720 }}>{t.description}</Typography>}
        <Box component="dl" sx={{ m: 0, mt: 2.5, display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr 1fr', sm: 'repeat(4, 1fr)' } }}>
          <Fact label="Minimum quality" value={t.min_quality_score} note="of 100" />
          <Fact label="Required sections" value={t.mandatory_sections.length} />
          <Fact label="Standard questions" value={t.question_bank.length} note={`${mandatory} mandatory`} />
          <Fact label="Sign-offs needed" value={t.approval_roles.length} />
        </Box>
      </Box>
    </Card>
  );
}

function People({ t, canEdit, onSaved }: { t: Template; canEdit: boolean; onSaved: () => void }) {
  const [editing, setEditing] = useState(false);
  const roles = [...new Set([...t.mandatory_stakeholder_roles, ...t.approval_roles])];
  const mark = (yes: boolean, label: string) => (yes
    ? <CheckCircleOutlined titleAccess={label} fontSize="small" color="success" sx={{ display: 'block', mx: 'auto' }} />
    : <Box component="span" sx={muted}>–</Box>);
  return (
    <Card sx={{ height: '100%' }}>
      <PanelHeader title="Who is involved" action={canEdit && (
        <Button size="small" startIcon={<EditOutlined />} onClick={() => setEditing(true)}>Change</Button>
      )} />
      <Table size="small" aria-label="Who is involved">
        <TableHead>
          <TableRow>
            <TableCell sx={{ pl: 2.5 }}>Role</TableCell>
            <TableCell align="center">Takes part</TableCell>
            <TableCell align="center">Signs off</TableCell>
          </TableRow>
        </TableHead>
        <TableBody>
          {roles.map((r) => (
            <TableRow key={r}>
              <TableCell sx={{ pl: 2.5 }}>{humanize(r)}</TableCell>
              <TableCell align="center">{mark(t.mandatory_stakeholder_roles.includes(r), 'Must take part')}</TableCell>
              <TableCell align="center">{mark(t.approval_roles.includes(r), 'Must sign off')}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      <Typography variant="body2" sx={{ ...muted, px: 2.5, py: 1.5 }}>Sign-off needs multi-factor authentication.</Typography>
      {canEdit && (
        <PeopleEditor key={t.id} template={t} open={editing} onClose={() => setEditing(false)}
          onSaved={() => { setEditing(false); onSaved(); }} />
      )}
    </Card>
  );
}

function AiAuthority({ t }: { t: Template }) {
  // What AI may do first, then what is left to people.
  const actions = Object.entries(t.ai_authority).sort(([, a], [, b]) => Number(b) - Number(a));
  return (
    <Card sx={{ height: '100%' }}>
      <PanelHeader title="What AI may do" />
      <List disablePadding aria-label="What AI may do">
        {actions.map(([key, allowed]) => {
          const Icon = allowed ? CheckCircleOutlined : BlockOutlined;
          return (
            <ListItem key={key} sx={{ px: 2.5, py: 1, gap: 1.25 }}>
              <Icon aria-hidden fontSize="small" color={allowed ? 'success' : 'disabled'} />
              <Typography variant="body2" sx={{ flexGrow: 1 }}>{AI_ACTIONS[key] ?? humanize(key)}</Typography>
              <Typography variant="body2" sx={{ whiteSpace: 'nowrap', fontWeight: 600, color: allowed ? 'success.dark' : 'text.secondary' }}>
                {allowed ? 'Allowed' : 'Not allowed'}
              </Typography>
            </ListItem>
          );
        })}
      </List>
    </Card>
  );
}

function Sections({ t }: { t: Template }) {
  return (
    <Card>
      <PanelHeader title="Required sections" count={String(t.mandatory_sections.length)} />
      <Box component="ul" sx={{ m: 0, p: 2.5, listStyle: 'none', display: 'grid', columnGap: 4, rowGap: 2, gridTemplateColumns: { sm: '1fr 1fr' } }}>
        {t.mandatory_sections.map((s) => (
          <li key={s.key}>
            <Typography variant="body2" sx={{ fontWeight: 600 }}>{s.title}</Typography>
            {s.description && <Typography variant="body2" sx={muted}>{s.description}</Typography>}
          </li>
        ))}
      </Box>
    </Card>
  );
}

function Questions({ t }: { t: Template }) {
  const section = (key?: string | null) => t.mandatory_sections.find((s) => s.key === key)?.title ?? (key ? humanize(key) : undefined);
  return (
    <Card>
      <PanelHeader title="Standard questions" count={String(t.question_bank.length)} />
      {t.question_bank.length === 0 ? <Box sx={{ px: 2.5, py: 1 }}><Empty>This template has no standard questions.</Empty></Box> : (
        <List disablePadding aria-label="Standard questions">
          {t.question_bank.map((q, i) => (
            <ListItem key={q.key} divider={i < t.question_bank.length - 1} sx={{ px: 2.5, py: 1.5, gap: 2, alignItems: 'flex-start' }}>
              <Box sx={{ flexGrow: 1, minWidth: 0 }}>
                <Typography variant="body2" sx={{ fontWeight: 600 }}>{q.text}</Typography>
                <Typography variant="body2" sx={muted}>
                  {[section(q.section), q.suggested_role && `Usually answered by: ${humanize(q.suggested_role)}`].filter(Boolean).join(' · ')}
                </Typography>
                {q.rationale && <Typography variant="body2" sx={muted}>Why we ask: {q.rationale}</Typography>}
                {!!q.options?.length && <Typography variant="body2" sx={muted}>Choices: {q.options.join(', ')}</Typography>}
              </Box>
              <Chip size="small" variant="outlined" color={q.mandatory ? 'primary' : 'default'} label={q.mandatory ? 'Mandatory' : 'Optional'} />
            </ListItem>
          ))}
        </List>
      )}
    </Card>
  );
}

function TemplatesView({ list, onChanged }: { list: Template[]; onChanged: () => void }) {
  const { can } = useSession();
  const [params, setParams] = useSearchParams();
  const wide = useMediaQuery(useTheme().breakpoints.up('md'));
  const current = list.find((t) => t.code === params.get('template')) ?? list[0];
  if (!current) return <Card><Box sx={{ p: 2.5 }}><Empty>There are no active templates.</Empty></Box></Card>;
  const choose = (code: string) => setParams({ template: code }, { replace: true });
  return (
    <Grid container spacing={3} sx={{ alignItems: 'flex-start' }}>
      <Grid size={{ xs: 12, md: 4, lg: 3 }}>
        {wide ? (
          <Card component="nav" aria-label="Requirement types">
            <PanelHeader title="Requirement types" />
            <List disablePadding>
              {list.map((t) => (
                <ListItem key={t.id} disablePadding>
                  <ListItemButton selected={t.id === current.id} aria-current={t.id === current.id ? 'true' : undefined}
                    onClick={() => choose(t.code)} sx={{ px: 2.5, py: 1.25, display: 'block' }}>
                    <Typography variant="body2" sx={{ fontWeight: 600, color: t.id === current.id ? 'primary.dark' : 'text.primary' }}>{t.name}</Typography>
                    <Typography variant="body2" sx={muted}>Minimum quality {t.min_quality_score}</Typography>
                  </ListItemButton>
                </ListItem>
              ))}
            </List>
          </Card>
        ) : (
          <TextField select fullWidth label="Requirement type" value={current.code} onChange={(e) => choose(e.target.value)}
            sx={{ bgcolor: 'background.paper' }}>
            {list.map((t) => <MenuItem key={t.id} value={t.code}>{t.name}</MenuItem>)}
          </TextField>
        )}
      </Grid>
      <Grid size={{ xs: 12, md: 8, lg: 9 }}>
        <Stack spacing={3}>
          <Summary t={current} />
          <Grid container spacing={3}>
            <Grid size={{ xs: 12, lg: 6 }}><People t={current} canEdit={can('template.manage')} onSaved={onChanged} /></Grid>
            <Grid size={{ xs: 12, lg: 6 }}><AiAuthority t={current} /></Grid>
          </Grid>
          <Sections t={current} />
          <Questions t={current} />
        </Stack>
      </Grid>
    </Grid>
  );
}

function Templates() {
  const [tick, setTick] = useState(0);
  const templates = useApi(endpoints.templates, `templates|${tick}`);
  return <Loadable state={templates}>{(list) => <TemplatesView list={list} onChanged={() => setTick((n) => n + 1)} />}</Loadable>;
}

export function TemplatesPage() {
  return (
    <Stack spacing={3} sx={{ maxWidth: 1280 }}>
      <div>
        <Typography variant="h1" gutterBottom>Templates & policies</Typography>
        <Typography sx={{ ...muted, maxWidth: 760 }}>
          The rules each type of requirement must meet before it is approved. A change creates a new version;
          requirements keep the version they started with.
        </Typography>
      </div>
      <RequireUser><Templates /></RequireUser>
    </Stack>
  );
}
