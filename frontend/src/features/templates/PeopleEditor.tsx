import Alert from '@mui/material/Alert';
import Button from '@mui/material/Button';
import Checkbox from '@mui/material/Checkbox';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import Stack from '@mui/material/Stack';
import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableHead from '@mui/material/TableHead';
import TableRow from '@mui/material/TableRow';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import { useState } from 'react';

import { endpoints } from '../../shared/api/endpoints';
import type { Template } from '../../shared/api/types';
import { ActionError } from '../../shared/ui/common';
import { humanize } from '../../shared/ui/format';
import { useAction } from '../../shared/ui/useAction';

/** Roles offered in the Requirement Phase (the API accepts these and a few more). */
const ROLES = [
  'product_owner', 'business_analyst', 'compliance_officer', 'security', 'solution_architect', 'tech_lead',
  'qa_engineer', 'ux_designer', 'data_owner', 'operations', 'project_manager',
];
/** Control functions: removing their sign-off weakens a regulated approval, so it is called out. */
const CONTROL_ROLES = ['compliance_officer', 'security'];

/** Template managers change who takes part and who signs off; saving publishes a new version. */
export function PeopleEditor({ template, open, onClose, onSaved }: {
  template: Template; open: boolean; onClose: () => void; onSaved: () => void;
}) {
  const [takes, setTakes] = useState<string[]>(template.mandatory_stakeholder_roles);
  const [signs, setSigns] = useState<string[]>(template.approval_roles);
  const [note, setNote] = useState('');
  const action = useAction();
  const roles = [...new Set([...ROLES, ...template.mandatory_stakeholder_roles, ...template.approval_roles])];
  const toggle = (list: string[], set: (v: string[]) => void, role: string) =>
    set(list.includes(role) ? list.filter((r) => r !== role) : [...list, role]);
  const same = (a: string[], b: string[]) => a.length === b.length && a.every((r) => b.includes(r));
  const changed = !same(takes, template.mandatory_stakeholder_roles) || !same(signs, template.approval_roles);
  const droppedControls = CONTROL_ROLES.filter((r) => template.approval_roles.includes(r) && !signs.includes(r));
  const ready = changed && signs.length > 0 && note.trim().length >= 10;
  const close = () => {
    setTakes(template.mandatory_stakeholder_roles); setSigns(template.approval_roles); setNote(''); onClose();
  };
  return (
    <Dialog open={open} onClose={close} fullWidth maxWidth="sm">
      <DialogTitle>Who is involved in {template.name}</DialogTitle>
      <DialogContent>
        <Stack spacing={2}>
          <Typography variant="body2" color="text.secondary">
            Saving publishes version {template.version + 1}. Requirements already started keep version {template.version};
            new ones use the new version.
          </Typography>
          <Table size="small" aria-label="Edit who is involved">
            <TableHead>
              <TableRow>
                <TableCell>Role</TableCell>
                <TableCell align="center">Takes part</TableCell>
                <TableCell align="center">Signs off</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {roles.map((r) => (
                <TableRow key={r}>
                  <TableCell>{humanize(r)}</TableCell>
                  <TableCell align="center" padding="checkbox">
                    <Checkbox size="small" checked={takes.includes(r)} onChange={() => toggle(takes, setTakes, r)}
                      slotProps={{ input: { 'aria-label': `${humanize(r)} takes part` } }} />
                  </TableCell>
                  <TableCell align="center" padding="checkbox">
                    <Checkbox size="small" checked={signs.includes(r)} onChange={() => toggle(signs, setSigns, r)}
                      slotProps={{ input: { 'aria-label': `${humanize(r)} signs off` } }} />
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          {signs.length === 0 && <Alert severity="error">At least one role must sign off.</Alert>}
          {droppedControls.length > 0 && (
            <Alert severity="warning">
              {droppedControls.map(humanize).join(' and ')} will no longer sign off. For regulated changes, agree this with
              compliance first and record that in the reason.
            </Alert>
          )}
          <TextField label="Reason for the change" value={note} onChange={(e) => setNote(e.target.value)} multiline minRows={2}
            helperText="At least 10 characters. Kept in the audit trail with the new version." />
          <ActionError error={action.error} />
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={close}>Cancel</Button>
        <Button variant="contained" disabled={!ready || action.busy}
          onClick={() => void action.run(
            () => endpoints.publishTemplateVersion(
              template, { mandatory_stakeholder_roles: takes, approval_roles: signs }, note.trim()),
            () => { setNote(''); onSaved(); },
          )}>
          Publish version {template.version + 1}
        </Button>
      </DialogActions>
    </Dialog>
  );
}
