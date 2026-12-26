import GitHub from '@mui/icons-material/GitHub';
import Alert from '@mui/material/Alert';
import Button from '@mui/material/Button';
import Checkbox from '@mui/material/Checkbox';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import FormControlLabel from '@mui/material/FormControlLabel';
import LinearProgress from '@mui/material/LinearProgress';
import MenuItem from '@mui/material/MenuItem';
import Stack from '@mui/material/Stack';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import { useRef, useState } from 'react';

import { endpoints } from '../../shared/api/endpoints';
import { ApiError } from '../../shared/api/errors';
import type { CodeRepository, GitHubInstallation } from '../../shared/api/types';
import { useApi } from '../../shared/api/useApi';
import { ActionError } from '../../shared/ui/common';
import { useAction } from '../../shared/ui/useAction';
import { signInWithGitHub, type Verification } from './githubSignIn';
import { shortSha } from './labels';

function InstallationPicker({ projectId, installations, value, onChange, onChanged, disabled }: {
  projectId: string;
  installations: GitHubInstallation[];
  value?: number;
  onChange: (id: number) => void;
  onChanged: () => void;
  disabled: boolean;
}) {
  const [confirm, setConfirm] = useState(false);
  const unlink = useAction();
  const selected = installations.find((i) => i.installation_id === value);
  if (installations.length === 0) {
    return <Typography variant="body2" color="text.secondary">No GitHub account is linked to this project yet.</Typography>;
  }
  return (
    <Stack spacing={1}>
      <Stack direction="row" sx={{ gap: 1, alignItems: 'center' }}>
        <TextField select label="GitHub account" value={value ?? ''} onChange={(e) => onChange(Number(e.target.value))}
          disabled={disabled} sx={{ flexGrow: 1 }}>
          {installations.map((i) => (
            <MenuItem key={i.id} value={i.installation_id}>
              {i.account_login} · {i.account_type === 'Organization' ? 'organisation' : 'user'} ·{' '}
              {i.repository_selection === 'all' ? 'all repositories' : 'selected repositories'}
            </MenuItem>
          ))}
        </TextField>
        {selected && (
          <Button color="error" size="small" disabled={disabled || unlink.busy} onClick={() => setConfirm(true)}>Unlink</Button>
        )}
      </Stack>
      {confirm && selected && (
        <Alert severity="warning" action={(
          <>
            <Button color="inherit" size="small" onClick={() => setConfirm(false)}>Keep</Button>
            <Button color="error" size="small" disabled={unlink.busy}
              onClick={() => void unlink.run(() => endpoints.unlinkGitHubInstallation(projectId, selected.id), () => { setConfirm(false); onChanged(); })}>
              Unlink
            </Button>
          </>
        )}>
          Unlink {selected.account_login} from this project? Repositories connected through it lose access; their analysis
          history is kept. To remove the App from GitHub itself, do it in GitHub's settings.
        </Alert>
      )}
      <ActionError error={unlink.error} />
    </Stack>
  );
}

/** The GitHub account that signed in, from the server's "not installed" answer. */
function gitHubLogin(err: ApiError): string | undefined {
  const details = err.details as { github_login?: unknown } | null | undefined;
  return typeof details?.github_login === 'string' && details.github_login !== '?' ? details.github_login : undefined;
}

/** Connect a GitHub repository to the project and run its first analysis, through the
 * platform's GitHub App (the only way). The browser never holds a platform credential, and no
 * code is stored. */
export function ConnectRepositoryDialog({ open, projectId, onClose, onConnected }: {
  open: boolean;
  projectId: string;
  onClose: () => void;
  onConnected: () => void;
}) {
  const status = useApi(() => (open ? endpoints.githubStatus(projectId) : Promise.resolve(undefined)), `${projectId}|${open}`);
  const [linkTick, setLinkTick] = useState(0);
  const links = useApi(
    () => (open && status.data?.app_configured ? endpoints.githubInstallations(projectId) : Promise.resolve([])),
    `${projectId}|${open}|${status.data?.app_configured ?? ''}|${linkTick}`,
  );
  const [chosenInstallation, setInstallation] = useState<number>();
  const [repository, setRepository] = useState('');
  const [branch, setBranch] = useState('');
  const [authorised, setAuthorised] = useState(false);
  const [signingIn, setSigningIn] = useState(false);
  const [needsInstall, setNeedsInstall] = useState(false);
  const [signedInAs, setSignedInAs] = useState<string>();
  const [done, setDone] = useState<CodeRepository>();
  const abort = useRef<AbortController>(undefined);
  /** Counts closes of the dialog, so a step can tell it was cancelled by closing. */
  const closes = useRef(0);
  const action = useAction();
  const s = status.data;
  const installations = links.data ?? [];
  const installationId = chosenInstallation ?? installations[0]?.installation_id;
  const repos = useApi(
    () => (open && installationId ? endpoints.installationRepositories(projectId, installationId) : Promise.resolve([])),
    `${projectId}|${open}|${installationId ?? ''}|${linkTick}`,
  );

  const popup = async (start: { url: string; state: string }): Promise<Verification> => {
    abort.current = new AbortController();
    setSigningIn(true);
    try {
      return await signInWithGitHub(start.url, start.state, abort.current.signal);
    } finally {
      setSigningIn(false);
    }
  };
  /** Runs a step that may wait for the GitHub pop-up. Closing the dialog ends the wait quietly,
   * so the dialog opens clean next time instead of showing "cancelled". */
  const runStep = (step: () => Promise<void>) => {
    const opened = closes.current;
    void action.run(async () => {
      try {
        await step();
      } catch (err) {
        if (closes.current !== opened) return;
        throw err;
      }
    });
  };
  const close = () => {
    if (action.busy && !signingIn) return;
    closes.current += 1;
    abort.current?.abort();
    setRepository(''); setBranch(''); setAuthorised(false); setDone(undefined);
    setInstallation(undefined); setNeedsInstall(false); action.clear();
    onClose();
  };
  const linked = (links: GitHubInstallation[]) => {
    setNeedsInstall(false);
    setInstallation(links[0]?.installation_id);
    setLinkTick((t) => t + 1);
  };
  /** Sign in to GitHub and link the installations of the App this person can already use.
   * Nothing changes on GitHub, so an existing installation needs no "Update access". */
  const linkExisting = () => runStep(async () => {
    const result = await popup(await endpoints.signInToLinkGitHub(projectId));
    try {
      linked(await endpoints.linkGitHubInstallation(projectId, { code: result.code, state: result.state }));
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        setSignedInAs(gitHubLogin(err));
        setNeedsInstall(true);
      } else throw err;
    }
  });
  /** Install the App on a GitHub account (and choose its repositories) on GitHub. */
  const install = () => runStep(async () => {
    const result = await popup(await endpoints.startGitHubInstallation(projectId));
    if (!result.installationId) throw new Error('GitHub did not return an installation');
    linked(await endpoints.linkGitHubInstallation(projectId, {
      installation_id: result.installationId, code: result.code, state: result.state,
    }));
  });
  const connect = () => runStep(async () => {
    if (installationId === undefined) return;
    setDone(await endpoints.connectRepository(projectId, {
      installation_id: installationId, repository: repository.trim(), branch: branch.trim(),
    }));
    onConnected();
  });
  const ready = authorised && repository.trim().length >= 3 && installationId !== undefined;

  return (
    <Dialog open={open} onClose={close} maxWidth="sm" fullWidth aria-labelledby="connect-repo-title">
      <DialogTitle id="connect-repo-title">
        <Stack direction="row" sx={{ alignItems: 'center', gap: 1 }}><GitHub /> Connect GitHub repository</Stack>
      </DialogTitle>
      <DialogContent>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
          The platform reads the latest commit of the branch from GitHub and records what it finds: file paths,
          languages, structure and references. The code itself is never stored; GitHub stays the source of truth.
        </Typography>
        {done ? (
          <Alert severity="success">
            Connected {done.full_name} ({done.tracked_branch}) and analysed commit {shortSha(done.current_snapshot?.commit_sha)}:{' '}
            {(done.current_snapshot?.file_count ?? 0).toLocaleString()} files.
          </Alert>
        ) : s && (
          <Stack spacing={2}>
            {s.app_configured ? (
              <Alert severity="info">
                Connections go through the platform's GitHub App. Link a GitHub account or organisation once: on GitHub you
                choose which repositories the platform may read (read-only). The platform never holds a long-lived
                credential for them.
              </Alert>
            ) : (
              <Alert severity="warning">
                The GitHub App is not configured on this server yet, so repositories cannot be connected. An administrator
                sets it up; you never handle its credentials.
              </Alert>
            )}
            {s.app_configured && (
              <>
                <InstallationPicker projectId={projectId} installations={installations} value={installationId}
                  onChange={setInstallation} onChanged={() => { setInstallation(undefined); setLinkTick((t) => t + 1); }}
                  disabled={action.busy} />
                {needsInstall && (signedInAs ? (
                  <Alert severity="warning">
                    You signed in to GitHub as <strong>{signedInAs}</strong>, and the platform's GitHub App is not installed
                    on any account it can use. If that is the wrong account, switch account on github.com and press Connect
                    GitHub again. If it is the right one, install the App and choose the repositories it may read.
                  </Alert>
                ) : (
                  <Alert severity="info">
                    The platform's GitHub App is not installed on any GitHub account you can use yet. Install it on
                    GitHub and choose the repositories it may read.
                  </Alert>
                ))}
                <Stack direction="row" sx={{ gap: 1, flexWrap: 'wrap' }}>
                  <Button variant={needsInstall ? 'text' : 'outlined'} startIcon={<GitHub />} onClick={linkExisting}
                    disabled={action.busy}>
                    {installations.length ? 'Refresh from GitHub' : 'Connect GitHub'}
                  </Button>
                  <Button variant={needsInstall ? 'contained' : 'text'} onClick={install} disabled={action.busy}>
                    {installations.length ? 'Install on another account' : 'Install on GitHub'}
                  </Button>
                </Stack>
                {installationId !== undefined && (
                  <TextField select label="Repository" required value={repository} disabled={action.busy || repos.loading}
                    onChange={(e) => setRepository(e.target.value)}
                    helperText={repos.error ? 'The repositories could not be loaded.' : 'Repositories chosen for the platform on GitHub.'}>
                    {(repos.data ?? []).map((r) => (
                      <MenuItem key={r.github_id} value={r.full_name}>{r.full_name} · {r.visibility}</MenuItem>
                    ))}
                  </TextField>
                )}
              </>
            )}
            <TextField label="Branch" value={branch} onChange={(e) => setBranch(e.target.value)}
              placeholder="Default branch" disabled={action.busy}
              helperText="The branch to follow. Leave empty for the repository's default branch."
              slotProps={{ htmlInput: { maxLength: 200 } }} />
            <FormControlLabel
              control={<Checkbox checked={authorised} onChange={(e) => setAuthorised(e.target.checked)} disabled={action.busy} />}
              label="I am authorised to let the platform read this repository for requirement analysis." />
            {action.busy && (
              <>
                <LinearProgress aria-label="Working" />
                <Typography variant="body2" color="text.secondary">
                  {signingIn ? 'Waiting for you to finish on GitHub in the pop-up window…' : 'Talking to GitHub…'}
                </Typography>
              </>
            )}
          </Stack>
        )}
        <ActionError error={action.error} />
      </DialogContent>
      <DialogActions>
        {done ? <Button variant="contained" onClick={close}>Done</Button> : (
          <>
            <Button onClick={signingIn ? () => abort.current?.abort() : close} disabled={action.busy && !signingIn}>
              {signingIn ? 'Cancel sign-in' : 'Cancel'}
            </Button>
            <Button variant="contained" onClick={connect} disabled={action.busy || !ready}>Connect</Button>
          </>
        )}
      </DialogActions>
    </Dialog>
  );
}
